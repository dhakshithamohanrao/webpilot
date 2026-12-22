"""Regenerates the Phase 2 pictures: portals, the approval prompt and the masked audit log.

Everything shown comes from a real run of a scripted task with made-up people.
"""

from __future__ import annotations

import html
import io
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from playwright.sync_api import Page
from sqlalchemy import select

from evals.de_forms.checkers import load_tasks
from evals.de_forms.portals import PORTALS
from evals.de_forms.scripted import scripted_steps
from evals.de_forms.server import serve
from webpilot.actions.executor import BrowserSession
from webpilot.agent.graph import run_agent
from webpilot.cli import approve_in_terminal
from webpilot.memory.profile import Profile
from webpilot.models.scripted import ScriptedModel
from webpilot.policy.allowlist import Allowlist
from webpilot.policy.gate import Answer, ApprovalRequest, Gate
from webpilot.runs import RunFolder
from webpilot.security.pii import Redactor
from webpilot.storage.audit import AuditLog, Step

IMAGES = Path(__file__).parents[1] / "docs" / "images" / "p2"
TASK = next(task for task in load_tasks() if task.id == "krankenkasse_01")


def _picture(page: Page, body: str, path: Path) -> None:
    page.set_content(f"<body style='margin:0;display:inline-block'>{body}</body>")
    page.locator("body > *").screenshot(path=path)


def _terminal(text: str) -> str:
    style = (
        "font:14px/1.45 Consolas,monospace;background:#1e1e1e;color:#e6e6e6;padding:16px;margin:0"
    )
    return f"<pre style='{style};display:inline-block'>{html.escape(text)}</pre>"


def _table(steps: list[Step]) -> str:
    columns = ("number", "target", "action", "policy_label", "policy_rule", "approver", "outcome")
    cell = "border:1px solid #c5ccd6;padding:6px 8px;text-align:left;vertical-align:top"

    def value(step: Step, name: str) -> str:
        if name == "action":
            shown = {k: v for k, v in step.action.items() if k in {"kind", "text", "option"} and v}
            return ", ".join(f"{k}: {v}" for k, v in shown.items())
        return str(getattr(step, name) or "")

    head = "".join(f"<th style='{cell};background:#eef1f5'>{c}</th>" for c in columns)
    rows = "".join(
        "<tr>" + "".join(f"<td style='{cell}'>{html.escape(value(s, c))}</td>" for c in columns)
        + "</tr>"
        for s in steps
    )  # fmt: skip
    style = (
        "border-collapse:collapse;font:13px/1.4 Segoe UI,sans-serif;background:#fff;width:1080px"
    )
    return f"<table style='{style}'><tr>{head}</tr>{rows}</table>"


def capture() -> None:
    IMAGES.mkdir(parents=True, exist_ok=True)
    shown = io.StringIO()

    def approve(request: ApprovalRequest) -> Answer:
        with (
            redirect_stdout(shown),
            patch("builtins.input", lambda prompt: print(prompt + "y") or "y"),
        ):
            return approve_in_terminal(request)

    with TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        folder = Path(temp)
        for name, portal in PORTALS.items():
            with (
                serve(portal, 3, folder / f"{name}.sqlite") as (url, _),
                BrowserSession(Allowlist.for_start_url(url)) as session,
            ):
                session.goto(url)
                session.page.get_by_role("button", name="Nur notwendige Cookies").click()
                session.page.screenshot(path=IMAGES / f"portal_{name}.png")

        log = AuditLog(f"sqlite:///{(folder / 'audit.sqlite').as_posix()}")
        profile = Profile(TASK.profile)
        run = RunFolder(folder / "runs", Redactor(profile.private_values), log)
        with (
            serve(PORTALS[TASK.portal], TASK.seed, folder / "portal.sqlite") as (url, _),
            BrowserSession(Allowlist.for_start_url(url), key_delay_ms=0) as session,
        ):
            run.start(url=url, goal=TASK.goal, model="scripted", prompt="")
            session.goto(url)
            state = run_agent(
                TASK.goal, session, ScriptedModel(scripted_steps(TASK)), gate=Gate(),
                approve=approve, profile=profile, recorder=run,
            )  # fmt: skip
        if state.status != "success":
            raise SystemExit(f"the run failed: {state.message}")
        with log.session() as db:
            steps = list(db.scalars(select(Step).order_by(Step.number)))
            table = _table([steps[1], *steps[-7:-1]])
        log.close()
        review = sorted(run.path.glob("step_*.png"))[-3]
        (IMAGES / "screenshot_masked.png").write_bytes(review.read_bytes())

    with BrowserSession(Allowlist()) as session:
        _picture(session.page, _terminal(shown.getvalue().strip()), IMAGES / "approval_cli.png")
        _picture(session.page, table, IMAGES / "audit_masked.png")


if __name__ == "__main__":
    capture()
