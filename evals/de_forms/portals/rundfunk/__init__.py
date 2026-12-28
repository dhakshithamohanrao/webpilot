"""Moving house, reported to a service that collects a broadcasting fee (Rundfunkbeitrag style)."""

from __future__ import annotations

import re

from ...fields import Field, Portal, Step, Values, date, iban, plz


def _fee_number(value: str) -> str | None:
    if re.fullmatch(r"\d{9}", value):
        return None
    return "Die Beitragsnummer besteht aus 9 Ziffern ohne Leerzeichen."


def _other_number(values: Values) -> tuple[str, str] | None:
    if values.get("zahlt_schon") == "Ja" and values.get("andere_nummer") == values.get(
        "beitragsnummer"
    ):
        return "andere_nummer", "Bitte geben Sie die Beitragsnummer der anderen Person an."
    return None


PORTAL = Portal(
    name="rundfunk",
    organisation="Beitragsstelle Musterland",
    title="Umzug melden",
    submit_label="Änderung verbindlich absenden",
    done_text="Ihre Änderung ist eingegangen.",
    steps=(
        Step(
            "Beitragskonto",
            (
                Field(
                    "beitragsnummer",
                    "Beitragsnummer",
                    rule=_fee_number,
                    hint="9 Ziffern, ohne Leerzeichen",
                ),
                Field("vorname", "Vorname"),
                Field("nachname", "Nachname", other_labels=("Familienname",)),
                Field("geburtsdatum", "Geburtsdatum", rule=date, hint="TT.MM.JJJJ"),
            ),
        ),
        Step(
            "Umzug",
            (
                Field("alt_strasse", "Alte Wohnung: Straße und Hausnummer"),
                Field("alt_plz", "Alte Wohnung: PLZ", rule=plz),
                Field("alt_ort", "Alte Wohnung: Ort"),
                Field("strasse", "Neue Wohnung: Straße und Hausnummer"),
                Field("plz", "Neue Wohnung: PLZ", rule=plz),
                Field("ort", "Neue Wohnung: Ort"),
                Field(
                    "umzugsdatum",
                    "Umzugsdatum",
                    rule=date,
                    hint="TT.MM.JJJJ",
                    other_labels=("Tag des Umzugs",),
                ),
            ),
        ),
        Step(
            "Beitrag für die neue Wohnung",
            (
                Field(
                    "zahlt_schon",
                    "Zahlt dort schon jemand den Beitrag?",
                    "radio",
                    ("Ja", "Nein"),
                ),
                Field("andere_person", "Name dieser Person", show_if=("zahlt_schon", "Ja")),
                Field(
                    "andere_nummer",
                    "Beitragsnummer dieser Person",
                    rule=_fee_number,
                    show_if=("zahlt_schon", "Ja"),
                ),
                Field(
                    "zahlungsweise",
                    "Zahlungsweise",
                    "select",
                    ("vierteljährlich", "halbjährlich", "jährlich"),
                    show_if=("zahlt_schon", "Nein"),
                    other_labels=("Wie oft möchten Sie zahlen?",),
                ),
                Field("iban", "IBAN", rule=iban, show_if=("zahlt_schon", "Nein")),
            ),
            check=_other_number,
        ),
    ),
)
