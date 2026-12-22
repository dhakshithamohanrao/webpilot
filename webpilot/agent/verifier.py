"""Decides whether an action had its intended effect. Fixed rules first, the model if unsure."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from webpilot.actions.executor import ActionResult
from webpilot.actions.schema import Action, Click, Finish, Select, Type, Upload
from webpilot.perception.page_state import PageState


class Check(BaseModel):
    outcome: Literal["ok", "failed", "unsure"]
    detail: str
    by: Literal["rule", "model"] = "rule"


def _entered(action: Type | Select | Upload) -> str:
    match action:
        case Type():
            return action.text
        case Select():
            return action.option
        case Upload():
            return action.file


def check_by_rules(
    action: Action, result: ActionResult, before: PageState, after: PageState
) -> Check:
    if not result.ok:
        return Check(outcome="failed", detail=result.error or "the action failed")

    if isinstance(action, Finish):
        if not action.success:
            return Check(outcome="ok", detail="the agent gave up")
        if after.errors:
            return Check(outcome="failed", detail=f"the page still shows: {after.errors[0]}")
        return Check(outcome="unsure", detail="the agent says the goal is reached")

    new_errors = [error for error in after.errors if error not in before.errors]
    if new_errors:
        return Check(outcome="failed", detail=f"the page shows: {'; '.join(new_errors[:5])}")

    if isinstance(action, Type | Select | Upload) and result.value_after is not None:
        wanted = _entered(action)
        if " ".join(result.value_after.split()) == " ".join(wanted.split()):
            return Check(outcome="ok", detail=f"the field holds {result.value_after!r}")
        return Check(
            outcome="failed", detail=f"the field holds {result.value_after!r}, not {wanted!r}"
        )

    if isinstance(action, Click):
        if after.url != before.url:
            return Check(outcome="ok", detail=f"moved to {after.url}")
        if after.fingerprint != before.fingerprint:
            return Check(outcome="ok", detail="the page changed")
        return Check(outcome="unsure", detail="the click changed nothing readable")

    return Check(outcome="ok", detail="done")
