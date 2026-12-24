"""Asks a small, cheap model for easy steps and a large one for the rest.

Whatever chooses between them, a step that cannot be undone and the claim to be finished always
come from the large model, and so do all checks.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from webpilot.actions.schema import AskHuman, Finish
from webpilot.memory.experience import Experience
from webpilot.models.base import ModelError, Proposal, Route, Signals, Usage, Verdict, VisionLLM
from webpilot.perception.page_state import PageState
from webpilot.policy.classifier import classify

MANY_ELEMENTS = 30
LOW_CONFIDENCE = 0.8
FEATURES = ("always", "new page", "elements", "error", "doubt")

Chooser = Callable[[Signals], str]
"""Says why the large model is needed, or nothing if the small one will do."""


def by_rules(signals: Signals) -> str:
    if signals.error:
        return "the last step went wrong"
    if signals.new_page:
        return "this page is new"
    if signals.elements > MANY_ELEMENTS:
        return "the page is crowded"
    if signals.confidence is not None and signals.confidence < LOW_CONFIDENCE:
        return "the small model was unsure"
    return ""


class Learned(BaseModel):
    """Logistic regression, trained by `evals/cost_frontier.py`."""

    model_config = ConfigDict(frozen=True)
    weights: tuple[float, ...]
    threshold: float

    def chance(self, signals: Signals) -> float:
        """How likely the small model gets this step wrong."""
        total = sum(w * x for w, x in zip(self.weights, features(signals), strict=True))
        return 1 / (1 + math.exp(-max(min(total, 30.0), -30.0)))

    def __call__(self, signals: Signals) -> str:
        chance = self.chance(signals)
        return f"{chance:.0%} chance of a mistake" if chance >= self.threshold else ""

    @classmethod
    def load(cls, path: Path) -> Learned:
        return cls.model_validate_json(path.read_text("utf-8"))


def features(signals: Signals) -> tuple[float, ...]:
    doubt = 0.0 if signals.confidence is None else 1 - signals.confidence
    return (1.0, signals.new_page, min(signals.elements / MANY_ELEMENTS, 3), signals.error, doubt)


class Watcher:
    """Works out the signals of one run."""

    def __init__(self) -> None:
        self._seen: set[str] = set()

    def look(self, page: PageState, history: Sequence[str]) -> Signals:
        layout = json.dumps([page.title, *((e.role, e.name) for e in page.elements)])
        new = layout not in self._seen
        self._seen.add(layout)
        # A website can write "-> failed:" itself. That only makes the large model step in.
        failed = bool(history) and " -> failed: " in history[-1]
        return Signals(new_page=new, elements=len(page.elements), error=failed or bool(page.errors))


class Router:
    """One per run, because it remembers which pages it has seen."""

    def __init__(self, small: VisionLLM, large: VisionLLM, choose: Chooser = by_rules) -> None:
        self.name = f"{small.name} + {large.name}"
        self.small = small
        self.large = large
        self._choose = choose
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
        signals = self._watcher.look(page_state, history)
        spent = Usage()

        def ask(model: VisionLLM) -> tuple[Proposal, Usage]:
            return model.propose_action(
                goal, page_state, image, history, timeout_s=timeout_s, experience=experience
            )

        why = self._choose(signals)
        if not why:
            try:
                proposal, spent = ask(self.small)
            except ModelError as error:
                spent, why = error.usage, "the small model gave no usable answer"
            else:
                signals = signals.model_copy(update={"confidence": proposal.confidence})
                why = _final(proposal, page_state) or self._choose(signals)
                if not why:
                    route = Route(model=self.small.name, signals=signals)
                    return proposal.routed(route), spent
        try:
            proposal, usage = ask(self.large)
        except ModelError as error:
            raise ModelError(str(error), spent + error.usage) from error
        route = Route(model=self.large.name, why=why, signals=signals)
        return proposal.routed(route), spent + usage

    def check(
        self, expectation: str, page_state: PageState, image: bytes, *, timeout_s: float
    ) -> tuple[Verdict, Usage]:
        return self.large.check(expectation, page_state, image, timeout_s=timeout_s)


def _final(proposal: Proposal, page: PageState) -> str:
    """No chooser can overrule this."""
    if isinstance(proposal.action, Finish | AskHuman):
        return "only the large model may stop or ask"
    if classify(proposal.action, page).label == "irreversible":
        return "this step could not be undone"
    return ""


class Example(BaseModel):
    """One step of the small model and whether it was right."""

    signals: Signals
    wrong: bool


def train(examples: Sequence[Example], missed: float = 0.05, rounds: int = 3000) -> Learned:
    """The threshold lets at most the share `missed` of the wrong steps through."""
    wrong = sum(example.wrong for example in examples)
    if not 0 < wrong < len(examples):
        raise ValueError("training needs steps that were right and steps that were wrong")
    rows = [features(example.signals) for example in examples]
    weights = [0.0] * len(FEATURES)
    for _ in range(rounds):
        now = Learned(weights=tuple(weights), threshold=0)
        slope = [0.0] * len(weights)
        for row, example in zip(rows, examples, strict=True):
            error = now.chance(example.signals) - example.wrong
            for place, x in enumerate(row):
                slope[place] += error * x
        weights = [w - s / len(rows) - 0.0005 * w for w, s in zip(weights, slope, strict=True)]
    model = Learned(weights=tuple(weights), threshold=0)
    chances = sorted(model.chance(e.signals) for e in examples if e.wrong)
    return Learned(weights=model.weights, threshold=chances[int(len(chances) * missed)])


def save_examples(path: Path, examples: Iterable[Example]) -> None:
    with path.open("a", encoding="utf-8", newline="\n") as file:
        file.writelines(example.model_dump_json() + "\n" for example in examples)


def load_examples(path: Path) -> list[Example]:
    lines = path.read_text("utf-8").splitlines()
    return [Example.model_validate_json(line) for line in lines if line.strip()]
