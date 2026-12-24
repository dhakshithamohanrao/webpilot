"""Looks back at a finished run and drafts lessons for the next ones.

`by_rules` is free and only notices values that a form rejected first and accepted later in
another format. A model can notice more, see `question` and `StructuredModel.reflect`.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Sequence

from pydantic import BaseModel, Field

from webpilot.actions.schema import Select, Type
from webpilot.agent.state import AgentState, StepRecord
from webpilot.memory.lessons import Draft

_HOLDS = re.compile(r"the field holds ('.*'|\".*\")", re.S)
_ERRORS = re.compile(r"the page (?:still )?shows: (.*)", re.S)


class Reflection(BaseModel):
    lessons: list[Draft] = Field(description="At most three. Empty if nothing was learned.")


def shape(value: str) -> str:
    """The format without the content: "14.03.1992" becomes "99.99.9999"."""
    return re.sub(r"[^\W\d_]", "A", re.sub(r"\d", "9", value))


def by_rules(state: AgentState) -> list[Draft]:
    drafts: dict[str, Draft] = {}
    tried: dict[str, tuple[int, str]] = {}
    for place, step in enumerate(state.steps):
        if not isinstance(step.action, Type | Select):
            continue
        value = _value(step)
        before = tried.get(step.target)
        tried[step.target] = (place, value)
        label = step.target.partition('"')[2].rstrip('"')
        if before is None or not label or step.check.outcome != "ok":
            continue
        complaint = _complaint(state.steps[before[0] : place], label)
        difference = _difference(before[1], value)
        if complaint is not None and difference:
            said = f' It said: "{complaint}"' if complaint else ""
            text = f'Field "{label}": {difference}.{said}'
            drafts[label] = Draft(text=text, field=label, cause="format rejected")
    return list(drafts.values())[:3]


def _value(step: StepRecord) -> str:
    """What the field held. The action itself may only name a placeholder."""
    if match := _HOLDS.fullmatch(step.check.detail):
        return str(ast.literal_eval(match[1]))
    return step.action.text if isinstance(step.action, Type) else ""


def _complaint(steps: Sequence[StepRecord], label: str) -> str | None:
    """The website's error message, "" if it cannot be told which one, None if there was none."""
    for step in reversed(steps):
        if step.check.outcome == "failed" and (match := _ERRORS.fullmatch(step.check.detail)):
            messages = match[1].split("; ")
            word = label.split()[0].casefold()
            about = [message for message in messages if word in message.casefold()]
            return (about or messages)[0] if len(about or messages) == 1 else ""
    return None


def _difference(rejected: str, accepted: str) -> str:
    """Empty if the format was the same: then the value was wrong, which is no general lesson."""
    if "".join(rejected.split()) == "".join(accepted.split()):
        if rejected == accepted:
            return ""
        fewer = len(accepted) < len(rejected)
        return "type it without spaces" if fewer else "type it with spaces"
    old, new = shape(rejected), shape(accepted)
    if old == new or max(len(old), len(new)) > 30 or not rejected:
        return ""
    return f"the format {new} was accepted, {old} was not"


def question(state: AgentState, passed: bool, wrong_fields: Sequence[str]) -> str:
    """What a model is asked to reflect on. The check's answer is given without the values."""
    result = "The website stored exactly the right data." if passed else "The task failed."
    if wrong_fields:
        result += " Wrong fields: " + ", ".join(wrong_fields)
    steps = "\n".join(step.as_history() for step in state.steps)
    return f"Result: {result}\nEnded as: {state.status}\n\nSteps:\n{steps}"
