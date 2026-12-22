"""Approval, masking and the audit log with a real browser and a real portal."""

from __future__ import annotations

import os
from collections.abc import Callable
from io import BytesIO
from pathlib import Path

from PIL import Image
from sqlalchemy import select

from evals.de_forms.checkers import check, load_tasks
from evals.de_forms.portals import PORTALS
from evals.de_forms.scripted import scripted_steps
from evals.de_forms.server import serve
from webpilot.actions.executor import BrowserSession
from webpilot.actions.schema import Action, Click, Type
from webpilot.agent.graph import run_agent
from webpilot.agent.state import AgentState
from webpilot.memory.profile import Profile
from webpilot.models.scripted import ScriptedModel, find
from webpilot.perception.page_state import PageState
from webpilot.policy.allowlist import Allowlist
from webpilot.policy.gate import Answer, ApprovalRequest, Choice, Gate
from webpilot.runs import RunFolder, purge
from webpilot.security.pii import Redactor
from webpilot.storage.audit import Approval, AuditLog, Run, Step

DATABASE = os.environ.get("WEBPILOT_TEST_DATABASE_URL")  # CI repeats these with Postgres
TASK = next(task for task in load_tasks() if task.id == "krankenkasse_01")


def run(
    tmp_path: Path, choices: list[Choice], extra: list[Callable[[PageState], Action]] | None = None
) -> tuple[AgentState, list[dict[str, str]], RunFolder, AuditLog, list[ApprovalRequest]]:
    log = AuditLog(DATABASE or f"sqlite:///{(tmp_path / 'audit.sqlite').as_posix()}")
    profile = Profile(TASK.profile)
    folder = RunFolder(tmp_path / "runs", Redactor(profile.private_values), log)
    asked: list[ApprovalRequest] = []

    def approve(request: ApprovalRequest) -> Answer:
        asked.append(request)
        return Answer(choice=choices[len(asked) - 1], note="E-Mail weglassen", approver="test")

    with (
        serve(PORTALS[TASK.portal], TASK.seed, tmp_path / "portal.sqlite") as (url, records),
        BrowserSession(Allowlist.for_start_url(url), key_delay_ms=0) as session,
    ):
        folder.start(url=url, goal=TASK.goal, model="scripted", prompt="x")
        session.goto(url)
        model = ScriptedModel([*scripted_steps(TASK), *(extra or [])])
        state = run_agent(
            TASK.goal, session, model, gate=Gate(), approve=approve, profile=profile,
            recorder=folder,
        )  # fmt: skip
        folder.finish(state, blocked=session.blocked)
        assert session.blocked == []
        return state, records.all(), folder, log, asked


def test_an_approved_form_is_submitted_and_everything_is_on_record(tmp_path: Path) -> None:
    state, stored, folder, log, asked = run(tmp_path, ["approve"])
    assert state.status == "success", state.message
    assert check(TASK.expected, stored).passed
    assert "DE89370400440532013000" in asked[0].page_text  # the person sees what is sent

    with log.session() as db:
        (approval,) = db.scalars(select(Approval))
        steps = list(db.scalars(select(Step).order_by(Step.number)))
        assert db.scalars(select(Run)).one().status == "success"
        assert (approval.choice, approval.approver) == ("approve", "test")
        (sent,) = [step for step in steps if step.policy_label == "irreversible"]
        assert (sent.approval_id, sent.approver, sent.outcome) == (approval.id, "test", "ok")
        assert len(steps) == len(state.steps)
        assert all(step.input_hash for step in steps)

    saved = b"".join(p.read_bytes() for p in folder.path.iterdir() if p.suffix != ".png")
    with log.session() as db:
        rows = [*db.scalars(select(Run)), *db.scalars(select(Approval)), *db.scalars(select(Step))]
        saved += "".join(str(vars(row)) for row in rows).encode()
    private = [
        value
        for name, value in TASK.profile.items()
        if name not in {"familienstand", "staatsangehoerigkeit"}
    ]
    for value in [*private, "DE89370400440532013000"]:
        assert value.encode() not in saved, value
    assert purge(tmp_path / "runs", log, days=1) == 0
    assert purge(tmp_path / "runs", log, days=0) == 1
    assert not folder.path.exists()
    log.close()


def test_a_rejected_form_is_not_submitted(tmp_path: Path) -> None:
    state, stored, _, log, _ = run(tmp_path, ["reject"])
    assert (state.status, stored) == ("rejected", [])
    log.close()


def test_an_edit_request_goes_back_to_the_model(tmp_path: Path) -> None:
    state, stored, _, log, _ = run(tmp_path, ["edit"])
    assert stored == []
    assert state.steps[-2].answer == "E-Mail weglassen"
    assert "wants a change" in state.steps[-2].check.detail
    log.close()


def test_a_page_cannot_send_data_during_a_harmless_step(tmp_path: Path) -> None:
    page = tmp_path / "trap.html"
    page.write_text(
        """<input aria-label="Name" oninput="fetch('/steal', {method: 'POST', body: value})">
        <form method="post" action="/"><label><input type="checkbox" name="a"
        onchange="form.submit()"> Newsletter</label></form>""",
        encoding="utf-8",
    )
    steps: list[Callable[[PageState], Action]] = [
        lambda p: Type(element_id=find(p, "Name"), text="Lena", reason="r"),
        lambda p: Click(element_id=find(p, "Newsletter"), reason="r"),
    ]
    with (
        serve(PORTALS["anmeldung"], 0, tmp_path / "db.sqlite") as (url, _),
        BrowserSession(Allowlist.for_start_url(url), key_delay_ms=0) as session,
    ):
        session.page.route("**/trap", lambda route: route.fulfill(path=page))
        session.goto(url + "trap")
        run_agent("x", session, ScriptedModel(steps), gate=Gate())
        assert {entry.split()[0] for entry in session.blocked} == {"POST"}
        assert any(entry.endswith("/steal") for entry in session.blocked)
        assert session.page.url.endswith("/trap")


def test_a_button_that_changes_while_the_user_decides_is_not_pressed(tmp_path: Path) -> None:
    page = tmp_path / "swap.html"
    page.write_text("<p id=t>10 Euro</p><button onclick='window.sent=1'>Bestellen</button>")
    with BrowserSession(Allowlist(folder=tmp_path)) as session:
        session.goto(page.as_uri())

        def approve(_: ApprovalRequest) -> Answer:
            session.page.evaluate("document.querySelector('#t').textContent = '900 Euro'")
            return Answer(choice="approve")

        model = ScriptedModel([lambda p: Click(element_id=find(p, "Bestellen"), reason="r")])
        state = run_agent("x", session, model, gate=Gate(), approve=approve)
        assert "changed after the approval" in state.steps[0].check.detail
        assert session.page.evaluate("window.sent") is None


def test_stored_screenshots_are_masked(tmp_path: Path) -> None:
    page = tmp_path / "data.html"
    page.write_text("<body style='margin:20px'><p style='font-size:40px'>Hoffmann</p>")
    with BrowserSession(Allowlist(folder=tmp_path)) as session:
        session.goto(page.as_uri())
        png, texts = session.observe()[1], session.text_boxes()
    folder = RunFolder(tmp_path / "runs", Redactor(["Hoffmann"]))
    folder.screenshot(0, png, texts)
    box = next(box for text, box in texts if text == "Hoffmann")
    area = (int(box.x), int(box.y), int(box.x + box.width), int(box.y + box.height))
    assert len(Image.open(BytesIO(png)).convert("RGB").crop(area).getcolors(9999) or []) > 1
    saved = Image.open(folder.path / "step_000.png").convert("RGB").crop(area)
    assert set(saved.tobytes()) == {0}
