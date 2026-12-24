"""Typed actions: the only things the model is able to ask the browser to do."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class _Action(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    reason: str = Field(description="One sentence: why this is the right next step.")


class Click(_Action):
    """Click an element by id, or a pixel position when the page exposes no elements."""

    kind: Literal["click"] = "click"
    element_id: int | None = Field(default=None, description="Number of the element to click.")
    x: int | None = Field(default=None, description="Pixel x. Only when no elements are listed.")
    y: int | None = Field(default=None, description="Pixel y. Only when no elements are listed.")

    @model_validator(mode="after")
    def _one_target(self) -> Click:
        by_id = self.element_id is not None
        by_pixel = self.x is not None and self.y is not None
        if by_id == by_pixel:
            raise ValueError("give either element_id, or both x and y")
        return self


class Type(_Action):
    """Replace the content of a text field."""

    kind: Literal["type"] = "type"
    element_id: int
    text: str


class Select(_Action):
    """Choose an option of a dropdown by its visible label."""

    kind: Literal["select"] = "select"
    element_id: int
    option: str


class Upload(_Action):
    """Put one of the user's files into a file field, by its name."""

    kind: Literal["upload"] = "upload"
    element_id: int
    file: str = Field(description="Name of one of the files the user made available.")


class Scroll(_Action):
    kind: Literal["scroll"] = "scroll"
    direction: Literal["up", "down"]


class Navigate(_Action):
    kind: Literal["navigate"] = "navigate"
    url: str


class Wait(_Action):
    kind: Literal["wait"] = "wait"
    ms: int = Field(ge=0, le=10_000)


class AskHuman(_Action):
    kind: Literal["ask_human"] = "ask_human"
    question: str


class Finish(_Action):
    kind: Literal["finish"] = "finish"
    summary: str
    success: bool = Field(description="True only if the goal was fully reached.")


class SkillValue(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    field: str
    value: str


class UseSkill(_Action):
    """Fill in several fields at once with a skill from the list."""

    kind: Literal["use_skill"] = "use_skill"
    skill: str = Field(description="Name of one of the skills listed.")
    values: tuple[SkillValue, ...]


Action = Annotated[
    Click | Type | Select | Upload | Scroll | Navigate | Wait | AskHuman | Finish | UseSkill,
    Field(discriminator="kind"),
]
