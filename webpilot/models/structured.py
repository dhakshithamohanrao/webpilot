"""What the adapters share: the prompts, asking again after a bad answer, and adding up cost."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Literal

import anthropic
from pydantic import BaseModel, ValidationError

from webpilot.agent.prompts import load, wrap_untrusted
from webpilot.models.base import ModelError, Proposal, Usage, Verdict
from webpilot.perception.page_state import PageState

Effort = Literal["low", "medium"]
Sees = Literal["both", "image", "text"]
"""What the model is given of a page. Less than both is only meant for comparisons."""
_ATTEMPTS = 2


class Answer(BaseModel):
    text: str
    usage: Usage
    problem: str | None = None
    """Why the text is not usable, when the provider said so."""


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
    ) -> tuple[Proposal, Usage]:
        text = action_prompt(goal, self._text(page_state), history)
        image = self._image(image)
        return self._ask(self.name, load("system"), text, image, Proposal, "medium", timeout_s)

    def check(
        self, expectation: str, page_state: PageState, image: bytes, *, timeout_s: float
    ) -> tuple[Verdict, Usage]:
        text = f"Expectation:\n{expectation}\n\n{wrap_untrusted(self._text(page_state))}"
        image = self._image(image)
        return self._ask(self.check_name, load("check"), text, image, Verdict, "low", timeout_s)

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
    ) -> tuple[T, Usage]:
        usage = Usage()
        problem = ""
        for _ in range(_ATTEMPTS):
            try:
                answer = self._call(
                    model, system, text, image, output_schema(shape), effort, max(timeout_s, 1.0)
                )
            except ModelError as error:
                raise ModelError(str(error), usage + error.usage) from error
            usage += answer.usage
            if answer.problem:
                problem = answer.problem
                continue
            try:
                return shape.model_validate_json(answer.text), usage
            except ValidationError as error:
                problem = f"the answer did not fit the schema: {error.errors()[0]['msg']}"
        raise ModelError(problem, usage)

    def _cost(self, model: str, fallback: str, tokens_in: int, tokens_out: int) -> Usage:
        price_in, price_out = self.prices.get(model, self.prices[fallback])
        return Usage(
            input_tokens=tokens_in,
            output_tokens=tokens_out,
            cost_usd=(tokens_in * price_in + tokens_out * price_out) / 1_000_000,
        )


def action_prompt(goal: str, page: str, history: list[str]) -> str:
    """The question for the next action. Training examples use the same words."""
    past = "\n".join(history) or "(nothing yet)"
    return (
        f"Goal from the user:\n{goal}\n\nSteps so far:\n{past}\n\n"
        f"{wrap_untrusted(page)}\n\n{load('action')}"
    )


def output_schema(shape: type[BaseModel]) -> dict[str, Any]:
    """A plain JSON schema with every field required, so `kind` is never left out."""
    schema: dict[str, Any] = anthropic.transform_schema(shape)
    for part in [schema, *schema.get("$defs", {}).values()]:
        if "properties" in part:
            part["required"] = list(part["properties"])
    return schema
