"""What the agent knows while it works on a task."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field

from webpilot.actions.schema import Action
from webpilot.agent.verifier import Check
from webpilot.models.base import Route, Usage
from webpilot.policy.classifier import Decision
from webpilot.policy.gate import REVIEWER

Status = Literal[
    "running",
    "success",
    "gave_up",
    "step_cap",
    "time_cap",
    "cost_cap",
    "stuck",
    "model_error",
    "rejected",
    "stopped",
]


class Caps(BaseModel):
    """Limits per task, checked before every step.

    A model call that is already running can take the cost over its cap by that one call.
    Running calls are cut off when the time is up.
    """

    max_steps: int = Field(default=40, ge=1)
    max_seconds: float = Field(default=600, gt=0)
    max_cost_usd: float = Field(default=0.50, gt=0)


class StepRecord(BaseModel):
    number: int
    url: str
    mode: Literal["elements", "pixels"]
    plan: list[str]
    action: Action
    target: str = ""
    answer: str | None = None
    decision: Decision | None = None
    approval_id: str | None = None
    approver: str | None = None
    warning: str = ""
    """What looked like instructions for AI agents on the page, if anything did."""
    skill: str = ""
    """The skill this step was part of. Empty if the model chose the step itself."""
    route: Route | None = None
    """Which model chose this step, if there were two."""
    input_hash: str = ""
    """Hash of everything the model was given for this step."""
    at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    check: Check
    usage: Usage
    seconds: float

    def as_history(self) -> str:
        a = self.action
        details = a.model_dump(
            exclude={"kind", "reason", "element_id", "summary", "success"}, exclude_none=True
        )
        said = " ".join(f"{key}={value!r}" for key, value in details.items())
        line = " ".join(part for part in (f"{self.number}. {a.kind}", self.target, said) if part)
        line += f" -> {self.check.outcome}: {self.check.detail}"
        who = self.approver if self.approver == REVIEWER else "user"
        return line + (f" | the {who} answered: {self.answer!r}" if self.answer is not None else "")


class AgentState(BaseModel):
    goal: str
    status: Status = "running"
    message: str = ""
    steps: list[StepRecord] = Field(default_factory=list)
    usage: Usage = Field(default_factory=Usage)
    site: str = ""
    """Title of the first page."""
    lessons_used: list[str] = Field(default_factory=list)

    @property
    def decisions(self) -> int:
        """Steps that the model had to choose."""
        return sum(not step.skill for step in self.steps)

    def history(self, last: int = 12) -> list[str]:
        """Recent steps in full. Of older ones, the values entered and answers stay."""
        recent = self.steps[-last:]
        older = [
            step
            for step in self.steps[:-last]
            if step.action.kind in {"type", "select", "upload", "ask_human"}
            and step.check.outcome != "failed"
        ]
        return [step.as_history() for step in (*older, *recent)]
