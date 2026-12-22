"""Saves each run to its own folder, so it can be looked at again later."""

from __future__ import annotations

import json
import secrets
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from webpilot.agent.state import AgentState, StepRecord


class RunFolder:
    """`run.json`, `steps.jsonl`, `step_000.png` onwards and `trace.zip`.

    The files show what was typed into the page, so `runs/` is never committed.
    """

    def __init__(self, root: Path) -> None:
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        self.path = root / f"{stamp}-{secrets.token_hex(3)}"
        self.path.mkdir(parents=True)

    @property
    def trace_path(self) -> Path:
        return self.path / "trace.zip"

    def screenshot(self, step: int, png: bytes) -> None:
        (self.path / f"step_{step:03d}.png").write_bytes(png)

    def step(self, record: StepRecord) -> None:
        with (self.path / "steps.jsonl").open("a", encoding="utf-8") as file:
            file.write(record.model_dump_json() + "\n")

    def finish(self, state: AgentState, **about: Any) -> None:
        summary = about | state.model_dump(exclude={"steps"}) | {"step_count": len(state.steps)}
        text = json.dumps(summary, indent=2, ensure_ascii=False)
        (self.path / "run.json").write_text(text + "\n", encoding="utf-8")
