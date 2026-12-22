"""The element record shared by perception, the prompt and the executor."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class Box(BaseModel):
    model_config = ConfigDict(frozen=True)
    x: float
    y: float
    width: float
    height: float


class Element(BaseModel):
    model_config = ConfigDict(frozen=True)
    id: int
    tag: str
    role: str
    name: str
    text: str = ""
    """The visible wording, which can differ from the name given to screen readers."""
    input_type: str = ""
    submits: bool = False
    """Pressing it sends the form it belongs to."""
    value: str = ""
    checked: bool | None = None
    expanded: bool | None = None
    """For headings and menus that open and close: whether it is open now."""
    options: tuple[str, ...] = ()
    required: bool = False
    invalid: bool = False
    enabled: bool = True
    in_viewport: bool = True
    box: Box

    @property
    def is_field(self) -> bool:
        return self.tag in {"input", "select", "textarea"} or self.role in {
            "textbox",
            "combobox",
            "checkbox",
            "radio",
        }
