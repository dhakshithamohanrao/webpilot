"""Two stand-ins without AI for trying the router: one makes no mistakes, one makes some.

How often the small one is wrong, how sure it says it is, and both prices are made up. So a result
with them only shows that the router works as built. It says nothing about AI models.
"""

from __future__ import annotations

from random import Random

from evals.answer_key import AnswerKey
from evals.de_forms.checkers import Task
from webpilot.actions.schema import Action, Click, Select, Type
from webpilot.memory.experience import Experience
from webpilot.memory.profile import Profile
from webpilot.models.base import Proposal, Usage, Verdict
from webpilot.models.router import Watcher
from webpilot.perception.page_state import PageState
from webpilot.team.agents import Plan, Review


class Work:
    """What has been filled in so far. Nobody looks at a field again unless the page complains."""

    def __init__(self, task: Task, repeat: int) -> None:
        self.task = task
        self.key = AnswerKey(task, repeat)
        self._done: set[str] = set()

    def next(self, page: PageState) -> Action:
        names = {element.name: element for element in page.elements}
        if "Nur notwendige Cookies" in names:
            return Click(element_id=names["Nur notwendige Cookies"].id, reason="Erst die Cookies.")
        for field in self.key.open_fields(page):
            label = self.key.label(field)
            element = names.get(label)
            settled = label in self._done and element is not None and element.value
            if page.errors or not settled:
                self._done.add(label)
                return self.key.fill(field, page)
        return self.key.move_on(page)


class StandIn:
    def __init__(self, name: str, work: Work, price: float, mistakes: Random | None = None) -> None:
        self.name = name
        self._work = work
        self._price = Usage(cost_usd=price)
        self._mistakes = mistakes
        self._watcher = Watcher()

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
        action = self._work.next(page_state)
        proposal = Proposal(plan=[], action=action)
        if self._mistakes is None:
            return proposal, self._price
        signals = self._watcher.look(page_state, history)
        chance = 0.01 + 0.15 * signals.new_page + 0.3 * signals.error
        wrong = self._mistakes.random() < chance and isinstance(action, Type | Select)
        if wrong:
            proposal = Proposal(plan=[], action=self._spoil(action, page_state))
        sure = self._mistakes.uniform(0.3, 0.9) if wrong else 1 - self._mistakes.betavariate(1, 12)
        return proposal.rated(sure), self._price

    def _spoil(self, action: Action, page: PageState) -> Action:
        random = self._mistakes or Random(0)  # noqa: S311
        if isinstance(action, Select):
            element = page.element(action.element_id)
            others = [o for o in (element.options if element else ()) if o != action.option]
            return action.model_copy(update={"option": random.choice(others or [action.option])})
        values = sorted({v for v in self._work.task.expected.values() if v})
        return action.model_copy(update={"text": random.choice(values)})

    def check(
        self, expectation: str, page_state: PageState, image: bytes, *, timeout_s: float
    ) -> tuple[Verdict, Usage]:
        return Verdict(ok=True, explanation="not judged"), self._price


def pair(task: Task, repeat: int, setup: str) -> tuple[StandIn, StandIn]:
    work = Work(task, repeat)
    random = Random(f"{task.id}/{repeat}/{setup}")  # noqa: S311  (the same mistakes every time)
    return StandIn("stand-in small", work, 0.001, random), StandIn("stand-in large", work, 0.01)


class StandInAdvisor:
    """Plans nothing useful, but its review compares the final page with the answer key.

    A real reviewer has no answer key. This one only shows that a veto works from end to end.
    """

    def __init__(self, task: Task) -> None:
        self._task = task

    def make_plan(self, question: str, *, timeout_s: float) -> tuple[Plan, Usage]:
        return Plan(done=[], sub_goal="Fill in this page.", remaining=[]), Usage(cost_usd=0.002)

    def review(self, question: str, *, timeout_s: float) -> tuple[Review, Usage]:
        # Before this the goal and the profile are listed, and those always hold the right values.
        question = question.partition("Step that needs approval:")[2]
        shown = Profile(self._task.profile).hide
        wrong = [
            name
            for name, value in self._task.expected.items()
            if value and shown(value) not in question
        ]
        problems = [f"The value for {name} is not right." for name in wrong]
        return Review(problems=problems, ok=not wrong), Usage(cost_usd=0.002)
