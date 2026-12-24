"""A stand-in that follows a fixed script. For tests and the key-free demo; it is not AI."""

from __future__ import annotations

from collections.abc import Callable, Iterable

from webpilot.actions.schema import Action
from webpilot.memory.experience import Experience
from webpilot.models.base import ModelError, Proposal, Usage, Verdict
from webpilot.perception.page_state import PageState

Step = Callable[[PageState], Action]


class ScriptedModel:
    name = "scripted"

    def __init__(
        self,
        steps: Iterable[Step],
        *,
        verdict: bool = True,
        usage: Usage | None = None,
    ) -> None:
        self._steps = iter(steps)
        self._verdict = verdict
        self._usage = usage or Usage()
        self.seen_history: list[list[str]] = []
        self.checks: list[str] = []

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
        self.seen_history.append(list(history))
        step = next(self._steps, None)
        if step is None:
            raise ModelError("the script has no more steps")
        return Proposal(plan=["follow the script"], action=step(page_state)), self._usage

    def check(
        self, expectation: str, page_state: PageState, image: bytes, *, timeout_s: float
    ) -> tuple[Verdict, Usage]:
        self.checks.append(expectation)
        return Verdict(ok=self._verdict, explanation="scripted verdict"), self._usage


def find(state: PageState, name: str, role: str | None = None) -> int:
    """The id of the element called `name`, or else the first whose label starts with it."""
    fitting = [e for e in state.elements if e.name.startswith(name) and role in (None, e.role)]
    if fitting:
        return min(fitting, key=lambda e: e.name != name).id
    raise LookupError(f"no {role or 'element'} called {name!r} on {state.url}")
