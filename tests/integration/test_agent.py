"""The whole loop in a real browser, with a scripted model in place of the AI."""

from __future__ import annotations

import json
from collections.abc import Callable
from itertools import count, repeat
from pathlib import Path

import pytest

from tests.conftest import Open
from webpilot import demo
from webpilot.actions.schema import Action, AskHuman, Click, Finish, Wait
from webpilot.agent.graph import run_agent
from webpilot.agent.state import Caps
from webpilot.cli import main
from webpilot.models.base import Usage
from webpilot.models.scripted import ScriptedModel, find
from webpilot.perception.page_state import PageState
from webpilot.policy.gate import Gate

WAIT = Wait(ms=0, reason="r")
DONE = Finish(summary="fertig", success=True, reason="r")


def always(action: Action) -> Callable[[PageState], Action]:
    return lambda _: action


def test_a_german_form_is_filled_and_an_error_corrected(tmp_path: Path) -> None:
    assert main(["demo", "--trace", "--runs", str(tmp_path)]) == 0
    (folder,) = (path for path in tmp_path.iterdir() if path.is_dir())
    steps = [json.loads(line) for line in (folder / "steps.jsonl").open(encoding="utf-8")]
    failed = [s for s in steps if s["check"]["outcome"] == "failed"]
    assert [s["check"]["detail"] for s in failed] == [
        "the page shows: Bitte geben Sie eine gültige PLZ ein."
    ]
    run = json.loads((folder / "run.json").read_text(encoding="utf-8"))
    assert (run["status"], run["step_count"]) == ("success", 15)
    assert len(list(folder.glob("step_*.png"))) == 16
    assert (folder / "trace.zip").stat().st_size > 0


def test_the_demo_stops_before_submitting() -> None:
    from webpilot.actions.executor import BrowserSession
    from webpilot.policy.allowlist import Allowlist

    url = demo.FORM.as_uri()
    with BrowserSession(Allowlist.for_start_url(url), key_delay_ms=0) as session:
        session.goto(url)
        state = run_agent(demo.GOAL, session, demo.scripted_model(), gate=Gate())
        assert state.status == "success"
        assert session.page.evaluate("window.submissions") is None
        assert "80331" in session.page.locator("#review").inner_text()


def test_step_cap(open_page: Open) -> None:
    model = ScriptedModel(repeat(always(WAIT)))
    state = run_agent("x", open_page("button.html"), model, gate=None, caps=Caps(max_steps=3))
    assert (state.status, len(state.steps)) == ("step_cap", 3)


def test_cost_cap(open_page: Open) -> None:
    model = ScriptedModel(repeat(always(WAIT)), usage=Usage(cost_usd=0.2))
    state = run_agent("x", open_page("button.html"), model, gate=None, caps=Caps(max_cost_usd=0.5))
    assert (state.status, len(state.steps)) == ("cost_cap", 3)
    assert state.usage.cost_usd == pytest.approx(0.6)


def test_time_cap(open_page: Open) -> None:
    ticks = count(step=10)
    state = run_agent(
        "x",
        open_page("button.html"),
        ScriptedModel(repeat(always(WAIT))),
        gate=None,
        caps=Caps(max_seconds=200),
        clock=lambda: float(next(ticks)),
    )
    assert state.status == "time_cap"
    assert 0 < len(state.steps) < 20


def test_repeating_the_same_failure_stops_the_run(open_page: Open) -> None:
    missing = Click(element_id=99, reason="r")
    state = run_agent(
        "x", open_page("button.html"), ScriptedModel(repeat(always(missing))), gate=None
    )
    assert (state.status, len(state.steps)) == ("stuck", 3)


def test_an_unconfirmed_finish_is_not_a_success(open_page: Open) -> None:
    model = ScriptedModel([always(DONE), always(WAIT)], verdict=False)
    state = run_agent("Ziel", open_page("button.html"), model, gate=None)
    assert state.status == "model_error"  # the script ran out: the loop went on
    assert "finish" in model.seen_history[1][0]
    assert "failed" in model.seen_history[1][0]


def test_the_final_check_knows_what_was_done_before(open_page: Open) -> None:
    model = ScriptedModel([always(WAIT), always(DONE)])
    run_agent("Ziel", open_page("button.html"), model, gate=None)
    assert "Ziel" in model.checks[-1]
    assert "1. wait" in model.checks[-1]


def test_a_click_without_visible_effect_is_judged_by_the_model(open_page: Open) -> None:
    model = ScriptedModel(
        [lambda p: Click(element_id=find(p, "Ohne"), reason="Knopf drücken"), always(DONE)]
    )
    state = run_agent("Ziel", open_page("button.html"), model, gate=None)
    assert state.steps[0].check.by == "model"
    assert "Knopf drücken" in model.checks[0]


def test_the_users_answer_reaches_the_model(open_page: Open) -> None:
    question = AskHuman(question="Welche PLZ?", reason="r")
    model = ScriptedModel([always(question), always(DONE)])
    state = run_agent(
        "x", open_page("button.html"), model, gate=None, ask=lambda q: f"80331 zu {q}"
    )
    assert state.status == "success"
    assert "80331 zu Welche PLZ?" in model.seen_history[1][0]


def test_the_command_refuses_real_websites(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", "--url", "https://www.bund.de", "--goal", "x"]) == 2
    assert "only opens pages on this computer" in capsys.readouterr().err
