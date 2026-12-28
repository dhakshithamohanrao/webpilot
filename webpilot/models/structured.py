"""What the adapters share: the prompts, asking again after a bad answer, and adding up cost."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from collections.abc import Collection
from typing import Any, Literal

import anthropic
from pydantic import BaseModel, ValidationError

from webpilot.agent.prompts import load, wrap_untrusted
from webpilot.agent.reflection import Reflection
from webpilot.memory.experience import Experience
from webpilot.models.base import ModelError, Proposal, Usage, Verdict
from webpilot.perception.page_state import PageState
from webpilot.team.agents import Plan, Review
from webpilot.team.documents import Facts, Page

Effort = Literal["low", "medium"]
Sees = Literal["both", "image", "text"]
"""What the model is given of a page. Less than both is only meant for comparisons."""
_ATTEMPTS = 2


class Answer(BaseModel):
    text: str
    usage: Usage
    problem: str | None = None
    """Why the text is not usable, when the provider said so."""
    confidence: float | None = None
    """How sure the model was about its action, when the provider says so."""


class StructuredModel(ABC):
    """A model that is asked for JSON. Providers only implement `_call`."""

    prices: dict[str, tuple[float, float]]
    """USD per million tokens (input, output)."""
    sees: Sees = "both"

    def __init__(self, name: str, check_name: str) -> None:
        for model in (name, check_name):
            if model not in self.prices:
                raise ValueError(f"no price known for {model!r}; add it to the adapter first")
        self.name = name
        self.check_name = check_name

    @abstractmethod
    def _call(
        self,
        model: str,
        system: str,
        text: str,
        image: bytes,
        schema: dict[str, Any],
        effort: Effort,
        timeout_s: float,
    ) -> Answer:
        """Send one request, without a picture if `image` is empty.

        Raise ModelError if asking again would not help.
        """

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
        notes = experience.render() if experience else ""
        text = action_prompt(goal, self._text(page_state), history, notes)
        image = self._image(image)
        return self._ask(
            self.name, load("system"), text, image, Proposal, "medium", timeout_s,
            leave_out=() if experience and experience.skills else ("UseSkill", "SkillValue"),
        )  # fmt: skip

    def check(
        self, expectation: str, page_state: PageState, image: bytes, *, timeout_s: float
    ) -> tuple[Verdict, Usage]:
        text = f"Expectation:\n{expectation}\n\n{wrap_untrusted(self._text(page_state))}"
        image = self._image(image)
        return self._ask(self.check_name, load("check"), text, image, Verdict, "low", timeout_s)

    def reflect(self, question: str, *, timeout_s: float) -> tuple[Reflection, Usage]:
        """Lessons from a finished run, not checked yet (see `Memory.learn`)."""
        text = wrap_untrusted(question)
        return self._ask(self.check_name, load("reflect"), text, b"", Reflection, "low", timeout_s)

    def make_plan(self, question: str, *, timeout_s: float) -> tuple[Plan, Usage]:
        return self._ask(self.name, load("plan"), question, b"", Plan, "medium", timeout_s)

    def review(self, question: str, *, timeout_s: float) -> tuple[Review, Usage]:
        return self._ask(
            self.check_name, load("review"), question, b"", Review, "medium", timeout_s
        )

    def read_page(self, page: Page, *, timeout_s: float) -> tuple[Facts, Usage]:
        text = wrap_untrusted(page.text or "(This page is a picture without text.)")
        return self._ask(self.name, load("read"), text, page.picture, Facts, "medium", timeout_s)

    def _text(self, page: PageState) -> str:
        if self.sees != "image":
            return page.render()
        return f"URL: {page.url[:300]}\n(No element list. Read the numbers off the screenshot.)"

    def _image(self, image: bytes) -> bytes:
        return b"" if self.sees == "text" else image

    def _ask[T: BaseModel](
        self,
        model: str,
        system: str,
        text: str,
        image: bytes,
        shape: type[T],
        effort: Effort,
        timeout_s: float,
        leave_out: Collection[str] = (),
    ) -> tuple[T, Usage]:
        usage = Usage()
        schema = output_schema(shape, leave_out)
        problem = ""
        for _ in range(_ATTEMPTS):
            try:
                answer = self._call(model, system, text, image, schema, effort, max(timeout_s, 1.0))
            except ModelError as error:
                raise ModelError(str(error), usage + error.usage) from error
            usage += answer.usage
            if answer.problem:
                problem = answer.problem
                continue
            try:
                found = shape.model_validate_json(answer.text)
            except ValidationError as error:
                problem = f"the answer did not fit the schema: {error.errors()[0]['msg']}"
                continue
            if isinstance(found, Proposal):
                found.rated(answer.confidence)
            return found, usage
        raise ModelError(problem, usage)

    def _cost(self, model: str, fallback: str, tokens_in: int, tokens_out: int) -> Usage:
        price_in, price_out = self.prices.get(model, self.prices[fallback])
        return Usage(
            input_tokens=tokens_in,
            output_tokens=tokens_out,
            cost_usd=(tokens_in * price_in + tokens_out * price_out) / 1_000_000,
        )


def action_prompt(goal: str, page: str, history: list[str], notes: str = "") -> str:
    """The question for the next action. Training examples use the same words."""
    past = "\n".join(history) or "(nothing yet)"
    if notes:
        past += f"\n\n{notes}"
    return (
        f"Goal from the user:\n{goal}\n\nSteps so far:\n{past}\n\n"
        f"{wrap_untrusted(page)}\n\n{load('action')}"
    )


def output_schema(shape: type[BaseModel], leave_out: Collection[str] = ()) -> dict[str, Any]:
    """A plain JSON schema with every field required, so `kind` is never left out.

    `leave_out` names definitions that make no sense right now, such as skills if there are none.
    """
    schema: dict[str, Any] = anthropic.transform_schema(shape)
    if leave_out:
        schema = _without(schema, leave_out)
    for part in [schema, *schema.get("$defs", {}).values()]:
        if "properties" in part:
            part["required"] = list(part["properties"])
    return schema


def _without(node: Any, names: Collection[str]) -> Any:
    """`node` with neither the definitions called `names` nor anything that points to them."""
    refs = {f"#/$defs/{name}" for name in names}
    if isinstance(node, dict):
        return {key: _without(value, names) for key, value in node.items() if key not in names}
    if isinstance(node, list):
        return [
            _without(item, names)
            for item in node
            if not (isinstance(item, dict) and item.get("$ref") in refs)
        ]
    if isinstance(node, str):  # the SDK writes the list of all kinds into a description
        for ref in refs:
            node = re.sub(rf"'\w+': '{re.escape(ref)}'(, )?", "", node)
    return node
