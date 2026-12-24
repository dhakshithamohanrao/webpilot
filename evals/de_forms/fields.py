"""Building blocks for the practice portals: fields, their checks, and form steps."""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Literal

Values = Mapping[str, str]
COUNT = "_count"
"""How many entries a repeated section has."""
Rule = Callable[[str], str | None]


def plz(value: str) -> str | None:
    return None if re.fullmatch(r"\d{5}", value) else "Bitte geben Sie eine gültige PLZ ein."


def date(value: str) -> str | None:
    if re.fullmatch(r"\d{2}\.\d{2}\.\d{4}", value):
        try:
            datetime.strptime(value, "%d.%m.%Y")
        except ValueError:
            return "Dieses Datum gibt es nicht."
        return None
    return "Bitte geben Sie das Datum im Format TT.MM.JJJJ ein."


def iban(value: str) -> str | None:
    if " " in value:
        return "Bitte geben Sie die IBAN ohne Leerzeichen ein."
    if not re.fullmatch(r"DE\d{20}", value):
        return "Bitte geben Sie eine deutsche IBAN mit 22 Stellen ein."
    digits = value[4:] + "1314" + value[2:4]
    return None if int(digits) % 97 == 1 else "Die Prüfziffer der IBAN ist falsch."


def tax_id(value: str) -> str | None:
    """Steuer-ID: 11 digits, the last one an ISO 7064 check digit."""
    if not re.fullmatch(r"[1-9]\d{10}", value):
        return "Die Steuer-ID besteht aus 11 Ziffern ohne Leerzeichen."
    return None if tax_check_digit(value[:10]) == int(value[10]) else "Die Steuer-ID ist ungültig."


def tax_check_digit(first_ten: str) -> int:
    product = 10
    for digit in first_ten:
        total = (int(digit) + product) % 10 or 10
        product = total * 2 % 11
    return (11 - product) % 10


def insurance_number(value: str) -> str | None:
    if re.fullmatch(r"[A-Z]\d{9}", value):
        return None
    return "Die Versichertennummer besteht aus einem Großbuchstaben und 9 Ziffern."


def number(low: int, high: int) -> Rule:
    def rule(value: str) -> str | None:
        if re.fullmatch(r"\d{1,9}", value) and low <= int(value) <= high:
            return None
        return f"Bitte geben Sie eine ganze Zahl von {low} bis {high} ein."

    return rule


@dataclass(frozen=True)
class Field:
    name: str
    label: str
    kind: Literal["text", "select", "radio", "checkbox", "file"] = "text"
    options: tuple[str, ...] = ()
    rule: Rule | None = None
    optional: bool = False
    hint: str = ""
    show_if: tuple[str, str] | None = None
    """(field, value): only asked, and only stored, when that field has that value."""
    other_labels: tuple[str, ...] = ()
    """Wordings that other layouts use for the same field."""

    group: int = 0
    """For repeated sections: asked only if there are at least this many entries."""

    def error(self, value: str) -> str | None:
        if not value:
            if self.optional:
                return None
            return {
                "text": "Bitte füllen Sie dieses Feld aus.",
                "checkbox": "Bitte bestätigen Sie diese Angabe.",
                "file": "Bitte laden Sie eine Datei hoch.",
            }.get(self.kind, "Bitte wählen Sie eine Option.")
        if self.options and value not in self.options:
            return "Bitte wählen Sie eine Option."
        return self.rule(value) if self.rule else None

    def active(self, values: Values) -> bool:
        if self.group > int(values.get(COUNT, "1")):
            return False
        return self.show_if is None or values.get(self.show_if[0]) == self.show_if[1]


@dataclass(frozen=True)
class Step:
    title: str
    fields: tuple[Field, ...]
    check: Callable[[Values], tuple[str, str] | None] | None = None
    """An extra check over several fields; returns (field, error)."""
    repeats: str = ""
    """Label of the button that adds another entry."""
    most: int = 1


def merge(steps: tuple[Step, ...]) -> Step:
    """The same questions on one page."""

    def check(values: Values) -> tuple[str, str] | None:
        found = (step.check(values) for step in steps if step.check)
        return next((problem for problem in found if problem), None)

    repeated = next((step for step in steps if step.repeats), None)
    return Step(
        "Alle Angaben",
        tuple(f for step in steps for f in step.fields),
        check,
        repeated.repeats if repeated else "",
        repeated.most if repeated else 1,
    )


@dataclass(frozen=True)
class Portal:
    name: str
    organisation: str
    title: str
    steps: tuple[Step, ...]
    submit_label: str
    done_text: str
    review_title: str = "Angaben prüfen"
    extra: Callable[[Values], dict[str, str]] = field(default=lambda _values: {})
    """Values the portal works out itself and shows on the last page, such as a price."""

    @property
    def page_title(self) -> str:
        return f"{self.title} – {self.organisation}"

    def on_one_page(self) -> Portal:
        return replace(self, steps=(merge(self.steps),))

    def field(self, name: str) -> Field:
        return next(f for step in self.steps for f in step.fields if f.name == name)

    def record(self, values: Values) -> dict[str, str]:
        """What is stored: every active field, cleaned up."""
        return {
            f.name: values.get(f.name, "")
            for step in self.steps
            for f in step.fields
            if f.active(values)
        }
