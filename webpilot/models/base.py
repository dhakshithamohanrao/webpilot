"""What any model behind WebPilot has to offer, whoever hosts it."""

from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr

from webpilot.actions.schema import Action
from webpilot.memory.experience import Experience
from webpilot.perception.page_state import PageState


class Usage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0

    def __add__(self, other: Usage) -> Usage:
        return Usage(
            input_tokens=self.input_tokens + other.input_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
            cost_usd=self.cost_usd + other.cost_usd,
        )


class Signals(BaseModel):
    """What the router knows about a step."""

    model_config = ConfigDict(frozen=True)
    new_page: bool
    """This page has not been seen in this run."""
    elements: int
    error: bool
    """The last step failed, or the page shows an error message."""
    confidence: float | None = None
    """0 to 1: how sure the small model was. None if it was not asked or does not say."""


class Route(BaseModel):
    """Which model chose a step, and why it was the large one."""

    model_config = ConfigDict(frozen=True)
    model: str
    why: str = ""
    signals: Signals


class Proposal(BaseModel):
    """The model's answer for one step."""

    plan: list[str] = Field(description="Short remaining steps towards the goal, updated.")
    action: Action = Field(description="The single next action.")
    # Private, because the public fields are the form that the model has to fill in.
    _confidence: float | None = PrivateAttr(default=None)
    _route: Route | None = PrivateAttr(default=None)

    @property
    def confidence(self) -> float | None:
        return self._confidence

    @property
    def route(self) -> Route | None:
        return self._route

    def rated(self, confidence: float | None) -> Proposal:
        self._confidence = confidence
        return self

    def routed(self, route: Route) -> Proposal:
        self._route = route
        return self


class Verdict(BaseModel):
    explanation: str = Field(description="One sentence naming what on the page shows this.")
    ok: bool = Field(description="True if the page shows that the expectation was met.")


class ModelError(RuntimeError):
    """The model gave no usable answer. `usage` is what the attempts cost anyway."""

    def __init__(self, message: str, usage: Usage | None = None) -> None:
        super().__init__(message)
        self.usage = usage or Usage()


class VisionLLM(Protocol):
    name: str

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
        """Choose the next action. `image` is the screenshot with numbered boxes."""
        ...

    def check(
        self, expectation: str, page_state: PageState, image: bytes, *, timeout_s: float
    ) -> tuple[Verdict, Usage]:
        """Judge from the page whether `expectation` holds."""
        ...
