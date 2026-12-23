"""Solves a task with fixed steps. For tests and pictures; no AI is involved."""

from __future__ import annotations

from collections.abc import Callable

from evals.de_forms.checkers import Task
from evals.de_forms.fields import Field
from evals.de_forms.server import Look
from webpilot.actions.schema import Action, Click, Finish, Select, Type, Upload
from webpilot.models.scripted import find
from webpilot.perception.page_state import PageState

Step = Callable[[PageState], Action]


def scripted_steps(task: Task, repeat: int = 0) -> list[Step]:
    portal = task.make_portal()
    look = Look.from_seed(portal, task.layout(repeat))

    def pages(first: int, last: int) -> list[Step]:
        steps: list[Step] = []
        for step in portal.steps[first:last]:
            fields = [f for f in step.fields if f.name in task.expected]
            most = max((f.group for f in fields), default=1)
            steps += [_press(step.repeats)] * (most - 1)
            steps += [
                _fill(f, look.labels[f.name], task.expected[f.name], task.profile)
                for f in fields
                if task.expected[f.name]
            ]
            steps.append(_press(look.next_label))
        return steps

    steps = [_press("Nur notwendige Cookies")]
    if task.expire_at:
        steps += [*pages(0, task.expire_at - 1), _press("Neu beginnen")]
    steps += pages(0, len(portal.steps))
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
    if f.kind == "file":
        return lambda page: Upload(element_id=find(page, label), file=value, reason=reason)
    text = f"{{{{{f.name}}}}}" if profile.get(f.name) == value else value
    return lambda page: Type(element_id=find(page, label, "textbox"), text=text, reason=reason)
