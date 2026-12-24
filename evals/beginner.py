"""A stand-in that fills in forms by fixed rules, but copies some values in the wrong format.

It exists to try the memory without AI and without cost: it follows a lesson about spaces and uses
a skill whenever one fits. How much it improves says nothing about an AI model, because it was
written to do exactly that.
"""

from __future__ import annotations

from collections.abc import Generator

from evals.de_forms.checkers import Task
from evals.de_forms.fields import Field
from evals.de_forms.scripted import fill, press
from evals.de_forms.server import Look
from webpilot.actions.schema import Action, Finish, SkillValue, Type, UseSkill
from webpilot.memory.experience import Experience
from webpilot.models.base import ModelError, Proposal, Usage, Verdict
from webpilot.models.scripted import find
from webpilot.perception.page_state import PageState

NAME = "beginner (fixed rules, no AI)"
_Work = Generator[Action, tuple[PageState, Experience], None]


class Beginner:
    name = NAME

    def __init__(self, task: Task, repeat: int = 0) -> None:
        self._work = _work(task, repeat)
        next(self._work)

    def propose_action(
        self,
        goal: str,
        page_state: PageState,
        image: bytes,
        history: list[str],
        *,
        timeout_s: float,
        experience: Experience | None = None,
    ) -> tuple[Proposal, Usage]:
        try:
            action = self._work.send((page_state, experience or Experience()))
        except StopIteration:
            raise ModelError("the beginner does not know how to go on") from None
        return Proposal(plan=[], action=action), Usage()

    def check(
        self, expectation: str, page_state: PageState, image: bytes, *, timeout_s: float
    ) -> tuple[Verdict, Usage]:
        return Verdict(ok=True, explanation="not judged"), Usage()


def _work(task: Task, repeat: int) -> _Work:
    portal = task.make_portal()
    look = Look.from_seed(portal, task.layout(repeat))
    page, known = yield Finish(summary="", success=False, reason="Never sent, only starts this.")
    page, known = yield press("Nur notwendige Cookies")(page)
    rounds = [portal.steps]
    if task.expire_at:
        rounds.insert(0, portal.steps[: task.expire_at - 1])
    for place, steps in enumerate(rounds):
        if place:
            page, known = yield press("Neu beginnen")(page)
        for step in steps:
            fields = [f for f in step.fields if task.expected.get(f.name)]
            for _ in range(max((f.group for f in fields), default=1) - 1):
                page, known = yield press(step.repeats)(page)
            todo = {look.labels[f.name]: f for f in fields}
            while todo:
                action, done = _next(todo, task, page, known)
                page, known = yield action
                for label in done:
                    del todo[label]
            page, known = yield press(look.next_label)(page)
            if page.errors:
                for f in fields:
                    label, right = look.labels[f.name], task.expected[f.name]
                    if f.kind == "text" and _value(page, label) != right:
                        action = Type(
                            element_id=find(page, label, "textbox"), text=right, reason="Fehler."
                        )
                        page, known = yield action
                page, known = yield press(look.next_label)(page)
    page, known = yield press(portal.submit_label)(page)
    yield Finish(summary=portal.done_text, success=True, reason="Abgeschickt.")


def _value(page: PageState, label: str) -> str:
    element = page.element(find(page, label, "textbox"))
    return element.value if element else ""


def _next(
    todo: dict[str, Field], task: Task, page: PageState, known: Experience
) -> tuple[Action, list[str]]:
    for skill in known.skills:
        fitting = [step for step in skill.steps if step.label in todo]
        if len(fitting) >= 2:
            values = tuple(
                SkillValue(field=s.parameter, value=_first_try(todo[s.label], s.label, task, known))
                for s in fitting
            )
            use = UseSkill(skill=skill.name, values=values, reason="Mehrere Felder auf einmal.")
            return use, [step.label for step in fitting]
    label, f = next(iter(todo.items()))
    action = fill(f, label, task.expected[f.name], task.profile)(page)
    if isinstance(action, Type):
        action = action.model_copy(update={"text": _first_try(f, label, task, known)})
    return action, [label]


def _first_try(f: Field, label: str, task: Task, known: Experience) -> str:
    """The value as the profile has it, unless a lesson says that spaces are not wanted."""
    right, stored = task.expected[f.name], task.profile.get(f.name, "")
    if f.kind != "text" or "".join(stored.split()) != "".join(right.split()):
        return right
    warned = any(x.field == label and "without spaces" in x.text for x in known.lessons)
    return right if warned else f"{{{{{f.name}}}}}"
