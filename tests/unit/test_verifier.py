from __future__ import annotations

import pytest

from webpilot.actions.executor import ActionResult
from webpilot.actions.schema import Action, Click, Finish, Scroll, Type
from webpilot.agent.verifier import check_by_rules
from webpilot.perception.page_state import PageState

BEFORE = PageState(url="http://localhost/1", title="", elements=(), errors=("alt",))
CLICK = Click(element_id=1, reason="r")
TYPE = Type(element_id=1, text="80331", reason="r")
DONE = Finish(summary="s", success=True, reason="r")


@pytest.mark.parametrize(
    ("action", "result", "change", "outcome"),
    [
        (CLICK, ActionResult(ok=False, error="weg"), {}, "failed"),
        (CLICK, ActionResult(ok=True), {"url": "http://localhost/2"}, "ok"),
        (CLICK, ActionResult(ok=True), {"text": "neu"}, "ok"),
        (CLICK, ActionResult(ok=True), {}, "unsure"),
        (CLICK, ActionResult(ok=True), {"errors": ("alt", "PLZ ungültig")}, "failed"),
        (TYPE, ActionResult(ok=True, value_after="80331"), {}, "ok"),
        (TYPE, ActionResult(ok=True, value_after="8033"), {}, "failed"),
        (Scroll(direction="down", reason="r"), ActionResult(ok=True), {}, "ok"),
        (DONE, ActionResult(ok=True), {}, "failed"),
        (DONE, ActionResult(ok=True), {"errors": ()}, "unsure"),
        (DONE.model_copy(update={"success": False}), ActionResult(ok=True), {}, "ok"),
    ],
)
def test_rules(
    action: Action, result: ActionResult, change: dict[str, object], outcome: str
) -> None:
    after = BEFORE.model_copy(update=change)
    assert check_by_rules(action, result, BEFORE, after).outcome == outcome
