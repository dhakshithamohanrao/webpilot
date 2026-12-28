"""Saves each run to its own folder and to the audit log, with personal data masked."""

from __future__ import annotations

import json
import secrets
import shutil
from collections.abc import Iterable
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from webpilot.agent.state import AgentState, StepRecord
from webpilot.perception.elements import Box
from webpilot.policy.gate import Approval
from webpilot.security.pii import Redactor
from webpilot.storage import audit


class RunFolder:
    """`run.json`, `steps.jsonl` and `step_000.png` onwards, plus rows in the audit log.

    A Playwright trace would contain the page unmasked, so one is only saved on request.
    """

    def __init__(
        self, root: Path, redactor: Redactor | None = None, log: audit.AuditLog | None = None
    ) -> None:
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        self.path = root / f"{stamp}-{secrets.token_hex(3)}"
        self.path.mkdir(parents=True)
        self._redactor = redactor or Redactor()
        self._log = log
        self.about: dict[str, Any] = {}

    def mask(self, values: Iterable[str]) -> None:
        """Also hide these from now on."""
        self._redactor.add(values)

    @property
    def id(self) -> str:
        return self.path.name

    @property
    def trace_path(self) -> Path:
        return self.path / "trace.zip"

    def start(self, *, url: str, goal: str, model: str, prompt: str) -> None:
        about = {"url": url, "goal": goal, "model": model, "prompt": prompt}
        self.about = self._redactor.data(about)
        if self._log:
            self._log.add(
                audit.Run(
                    id=self.id,
                    started_at=datetime.now(UTC),
                    url=self.about["url"],
                    goal=self.about["goal"],
                    model=model,
                    prompt_hash=prompt,
                    status="running",
                    message="",
                    cost_usd=0.0,
                )
            )

    def screenshot(self, step: int, png: bytes, texts: list[tuple[str, Box]]) -> None:
        private = [box for text, box in texts if self._redactor.text(text) != text]
        if private:
            image = Image.open(BytesIO(png)).convert("RGB")
            draw = ImageDraw.Draw(image)
            for box in private:
                corner = (box.x + box.width + 1, box.y + box.height + 1)
                draw.rectangle((box.x - 1, box.y - 1, *corner), fill="black")
            buffer = BytesIO()
            image.save(buffer, "PNG")
            png = buffer.getvalue()
        (self.path / _picture(step)).write_bytes(png)

    def message(self, entry: dict[str, Any]) -> None:
        """Letters between the agents of a team."""
        entry = deepcopy(entry)
        message = entry.get("message") or entry["statusUpdate"]["status"]["message"]
        for part in message["parts"]:  # the media type is no text and has to stay valid
            part.update(self._redactor.data({k: part[k] for k in ("text", "data") if k in part}))
        with (self.path / "messages.jsonl").open("a", encoding="utf-8") as file:
            file.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def approval(self, step: int, approval: Approval) -> None:
        if not self._log:
            return
        request, answer = approval.request, approval.answer
        self._log.add(
            audit.Approval(
                id=approval.id,
                run_id=self.id,
                step=step,
                requested_at=approval.requested_at,
                decided_at=approval.decided_at,
                choice=answer.choice,
                approver=answer.approver,
                note=self._redactor.text(answer.note),
                target=request.target,
                rule=self._redactor.text(request.rule),
                payload_hash=request.payload_hash,
                fields=self._redactor.data(request.fields),
            )
        )

    def step(self, record: StepRecord) -> None:
        row = self._redactor.data(record.model_dump(mode="json", exclude={"input_hash", "at"}))
        decision = record.decision
        rule = self._redactor.label(decision.rule) if decision else "does not touch the page"
        if decision and decision.policy:
            rule += f" [{decision.policy}]"
        # Hashes and ids look like numbers to the masking rules, so they go around it.
        row |= {
            "action": row["action"] | {"kind": record.action.kind},
            "target": self._redactor.label(record.target),
            "decision": decision.model_dump() | {"rule": rule} if decision else None,
            "input_hash": record.input_hash,
            "route": record.route.model_dump() if record.route else None,
            "at": record.at.isoformat(),
            "approval_id": record.approval_id,
        }
        with (self.path / "steps.jsonl").open("a", encoding="utf-8") as file:
            file.write(json.dumps(row, ensure_ascii=False) + "\n")
        if self._log:
            self._log.add(
                audit.Step(
                    run_id=self.id,
                    number=record.number,
                    at=record.at,
                    url=row["url"],
                    screenshot=_picture(record.number - 1),
                    input_hash=record.input_hash,
                    reasoning=row["action"]["reason"],
                    action=row["action"],
                    target=row["target"],
                    policy_label=decision.label if decision else "read",
                    policy_rule=rule,
                    approval_id=record.approval_id,
                    approver=record.approver,
                    outcome=record.check.outcome,
                    detail=row["check"]["detail"],
                    cost_usd=record.usage.cost_usd,
                )
            )

    def finish(self, state: AgentState, **about: Any) -> None:
        summary = self._redactor.data(
            about | state.model_dump(exclude={"steps"}) | {"step_count": len(state.steps)}
        )
        text = json.dumps(self.about | summary, indent=2, ensure_ascii=False)
        (self.path / "run.json").write_text(text + "\n", encoding="utf-8")
        if self._log:
            self._log.finish(self.id, state.status, summary["message"], state.usage.cost_usd)


def _picture(step: int) -> str:
    return f"step_{step:03d}.png"


def purge(root: Path, log: audit.AuditLog, days: int) -> int:
    """Delete runs older than `days`: the rows in the audit log and their folders."""
    ids = log.purge(timedelta(days=days))
    for run_id in ids:
        shutil.rmtree(root / run_id, ignore_errors=True)
    return len(ids)
