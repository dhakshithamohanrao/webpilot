"""Masks personal data in text before it is stored.

Three layers: values known from the user's profile, patterns, and (if spaCy's German model is
installed) names found by a small language model.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from functools import lru_cache
from typing import Any

NameFinder = Callable[[str], list[str]]

_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    (
        "IBAN",
        re.compile(
            r"\b[A-Z]{2}\d{2}(?:[ \u00a0]?[A-Z0-9]{4}){2,7}(?:[ \u00a0]?[A-Z0-9]{1,3})?\b", re.I
        ),
    ),
    ("CARD", re.compile(r"\b\d{4}(?:[ -]?\d{4}){3}\b")),
    ("SOCIAL_SECURITY", re.compile(r"\b\d{2}[ ]?\d{6}[ ]?[A-Z][ ]?\d{3}\b", re.I)),
    ("INSURANCE_NUMBER", re.compile(r"\b[A-Z][ ]?\d{3}[ ]?\d{3}[ ]?\d{3}\b", re.I)),
    ("TAX_ID", re.compile(r"\b[1-9]\d[ /]?\d{3}[ /]?\d{3}[ /]?\d{3}\b")),
    ("DATE", re.compile(r"\b\d{1,2}\.[ ]?\d{1,2}\.[ ]?(?:19|20)\d{2}\b")),
    ("PHONE", re.compile(r"(?:\+49|\b0049|\b0\d{2,4}(?=[ /-]))[ \d/()-]{5,}\d")),
)


@lru_cache(maxsize=1)
def german_name_finder() -> NameFinder | None:
    """spaCy's small German model, or None when it is not installed."""
    try:
        import spacy

        nlp = spacy.load("de_core_news_sm", exclude=["parser", "lemmatizer", "tagger"])
    except (ImportError, OSError):
        return None
    return lambda text: [entity.text for entity in nlp(text).ents if entity.label_ == "PER"]


class Redactor:
    def __init__(self, known: Iterable[str] = (), names: NameFinder | None = None) -> None:
        self._values: set[str] = set()
        self._known: list[re.Pattern[str]] = []
        self.add(known)
        self._names = names

    def add(self, known: Iterable[str]) -> None:
        self._values |= {" ".join(value.split()) for value in known}
        self._known = [
            re.compile(
                r"(?<!\w)" + r"\s*".join(map(re.escape, value.replace(" ", ""))) + r"(?!\w)", re.I
            )
            for value in sorted(self._values, key=len, reverse=True)
            if len(value) >= 2
        ]

    def label(self, text: str) -> str:
        """For labels of buttons and fields, which the language model often takes for names."""
        return self._fixed(text)

    def text(self, text: str) -> str:
        text = self._fixed(text)
        if self._names:
            for name in sorted(set(self._names(text)), key=len, reverse=True):
                if not set(name) & set("[]\"'"):
                    text = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", "[NAME]", text)
        return text

    def _fixed(self, text: str) -> str:
        for pattern in self._known:
            text = pattern.sub("[PERSONAL]", text)
        for label, pattern in _PATTERNS:
            text = pattern.sub(f"[{label}]", text)
        return text

    def data(self, value: Any) -> Any:
        """Mask every string inside lists and dictionaries. Keys stay."""
        if isinstance(value, str):
            return self.text(value)
        if isinstance(value, dict):
            return {key: self.data(item) for key, item in value.items()}
        if isinstance(value, list | tuple):
            return [self.data(item) for item in value]
        return value
