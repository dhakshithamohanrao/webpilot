"""Solves a task with fixed steps. For tests and pictures; no AI is involved."""

from __future__ import annotations

from collections.abc import Callable

from evals.de_forms.checkers import Task
from evals.de_forms.fields import Field
from evals.de_forms.portals import PORTALS
from evals.de_forms.server import Look
from webpilot.actions.schema import Action, Click, Finish, Select, Type
from webpilot.models.scripted import find
from webpilot.perception.page_state import PageState

Step = Callable[[PageState], Action]


def scripted_steps(task: Task) -> list[Step]:
    portal = PORTALS[task.portal]
    look = Look.from_seed(portal, task.seed)
    steps: list[Step] = [_press("Nur notwendige Cookies")]
    for step in portal.steps:
        steps += [
            _fill(f, look.labels[f.name], task.expected[f.name], task.profile)
            for f in step.fields
            if task.expected.get(f.name)
        ]
        steps.append(_press(look.next_label))
    steps.append(_press(portal.submit_label))
    steps.append(lambda _: Finish(summary=portal.done_text, success=True, reason="Abgeschickt."))
    return steps


def _press(label: str) -> Step:
    return lambda page: Click(element_id=find(page, label), reason=f"{label} drücken.")


def _fill(f: Field, label: str, value: str, profile: dict[str, str]) -> Step:
    reason = f"{label} ausfüllen."
    if f.kind == "select":
        return lambda page: Select(element_id=find(page, label), option=value, reason=reason)
    if f.kind == "radio":
        return lambda page: Click(element_id=find(page, f"{label} {value}"), reason=reason)
    if f.kind == "checkbox":
        return lambda page: Click(element_id=find(page, label), reason=reason)
    text = f"{{{{{f.name}}}}}" if profile.get(f.name) == value else value
    return lambda page: Type(element_id=find(page, label, "textbox"), text=text, reason=reason)
