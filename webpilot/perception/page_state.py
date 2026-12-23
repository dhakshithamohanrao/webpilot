"""The compact text version of a page that goes into the prompt."""

from __future__ import annotations

import hashlib
from typing import Literal

from pydantic import BaseModel, ConfigDict

from webpilot.perception.elements import Element

DEFAULT_TOKEN_BUDGET = 3_000


def estimate_tokens(text: str) -> int:
    """A deliberately high guess (3 characters per token), so the budget holds for German."""
    return -(-len(text) // 3)


class PageState(BaseModel):
    model_config = ConfigDict(frozen=True)
    url: str
    title: str
    elements: tuple[Element, ...]
    errors: tuple[str, ...] = ()
    text: str = ""
    hidden_text: tuple[str, ...] = ()
    """Text that is in the page but that a person cannot see, such as white on white."""
    scroll_y: int = 0
    scroll_max: int = 0

    @property
    def mode(self) -> Literal["elements", "pixels"]:
        """`pixels` means nothing operable was found, so only positions can be clicked."""
        return "elements" if self.elements else "pixels"

    @property
    def fingerprint(self) -> str:
        """Changes when anything a user could notice changes."""
        return hashlib.sha256(self.model_dump_json().encode()).hexdigest()

    def element(self, element_id: int) -> Element | None:
        return next((e for e in self.elements if e.id == element_id), None)

    def render(self, budget: int = DEFAULT_TOKEN_BUDGET) -> str:
        head = [f"URL: {self.url[:300]}", f"Title: {self.title[:200]}"]
        if self.scroll_max:
            head.append(f"Scrolled {self.scroll_y} of {self.scroll_max} pixels")
        head += [f"ERROR SHOWN: {e}" for e in self.errors[:10]]
        if self.mode == "pixels":
            head.append("No elements found. Click by pixel position in the screenshot.")
        used = estimate_tokens("\n".join(head)) + 40  # room for the headings below

        # Most useful first; printed in page order afterwards.
        ranked = sorted(self.elements, key=lambda e: (not e.in_viewport, not e.is_field, e.id))
        kept: dict[int, str] = {}
        for element in ranked:
            line = _line(element)
            cost = estimate_tokens(line + "\n")
            if used + cost > budget:
                break
            used += cost
            kept[element.id] = line

        parts = [*head]
        if kept:
            parts += ["Elements:", *(kept[i] for i in sorted(kept))]
        if hidden := len(self.elements) - len(kept):
            parts.append(f"({hidden} more elements not listed; scroll to reach them)")
        room = (budget - used) * 3
        if self.text and room > 60:
            parts += ["Page text:", self.text[:room]]
        return "\n".join(parts)


def _line(e: Element) -> str:
    bits = [f'[{e.id}] {e.role} "{e.name}"']
    if e.checked is not None:
        bits.append("checked" if e.checked else "unchecked")
    elif e.is_field:
        bits.append(f'value="{e.value}"')
    if e.expanded is not None:
        bits.append("open" if e.expanded else "closed")
    if e.options:
        bits.append("options: " + " | ".join(e.options))
    flags = {
        "required": e.required,
        "INVALID": e.invalid,
        "disabled": not e.enabled,
        "off-screen": not e.in_viewport,
    }
    bits += [flag for flag, on in flags.items() if on]
    return " ".join(bits)
