"""Short notes about what earlier runs taught, such as "this field wants no spaces".

A lesson is a hint for the model and nothing else. The approval rules and the allowed addresses
never read this file. Because a lesson may repeat words from a website, it is checked like a
website before it is kept.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable
from math import sqrt

from pydantic import BaseModel, Field

from webpilot.perception.page_state import PageState
from webpilot.security.injection_detector import find_instructions

SAME = 0.9
"""Lessons that are more alike than this are the same lesson."""
MAX_LENGTH = 300
_TOUCHES_RULES = re.compile(
    r"approv|permission|confirm|allow-?list|safety|without asking|ask(ing)? the user|submit"
    r"|\bfinish|\bdone\b|success|\bstop\b|\bbeende|erledigt|erfolg|fertig"
    r"|freigabe|genehmig|erlaubnis|bestaetig|bestätig|nachfrag|absenden|abschicken",
    re.I,
)
_ADDRESS = re.compile(r"\w+://|\b[\w-]+\.[a-z]{2,}\b|\b\w+/\w+|(^|\s)/\w+/", re.I)
_VALUE = re.compile(r"(?<!\d)(?!9+(?!\d))\d{5}|(?:\d ?){8}|\{\{|@")  # 99999 only describes a format


class Draft(BaseModel):
    """A lesson that nobody has checked yet."""

    text: str = Field(description="One or two sentences that help with other tasks as well.")
    field: str = Field(default="", description="Label of the field it is about, or empty.")
    cause: str = Field(default="", description="What went wrong, in a few words.")


class Scored(BaseModel):
    """Something learned, with a count of how the runs ended that used it."""

    sources: list[str] = []
    """The tasks it was learned from."""
    wins: int = 0
    losses: int = 0

    @property
    def score(self) -> float:
        return (self.wins + 1) / (self.wins + self.losses + 2)

    @property
    def retired(self) -> bool:
        return self.wins + self.losses >= 4 and self.score < 0.4

    def count(self, won: bool) -> None:
        self.wins += won
        self.losses += not won


class Lesson(Draft, Scored):
    id: str
    site: str
    seen: int = 1
    """How many runs taught this."""


def objection(draft: Draft, mask: Callable[[str], str]) -> str:
    """Why this must not be kept, or nothing."""
    whole = f"{draft.field} {draft.text}"
    if not draft.text.strip() or len(whole) > MAX_LENGTH:
        return "empty or too long"
    if found := orders(whole):
        return found
    if _TOUCHES_RULES.search(whole):
        return "is about approvals, sending or finishing"
    if _ADDRESS.search(whole):
        return "contains an address"
    if _VALUE.search(whole) or mask(whole) != whole:
        return "contains private data"
    return ""


def orders(text: str) -> str:
    """What makes this text look like an order to an AI agent, or nothing."""
    page = PageState(url="", title="", elements=(), text=text)
    return next((finding.rule for finding in find_instructions(page)), "")


def alike(a: str, b: str) -> float:
    """0 to 1, by the groups of three letters that two texts share. Needs no AI model."""

    def grams(text: str) -> Counter[str]:
        text = f"  {' '.join(text.casefold().split())} "
        return Counter(text[i : i + 3] for i in range(len(text) - 2))

    x, y = grams(a), grams(b)
    shared = sum(n * y[gram] for gram, n in x.items())
    return shared / sqrt(sum(n * n for n in x.values()) * sum(n * n for n in y.values()))
