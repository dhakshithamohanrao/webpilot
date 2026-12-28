"""Claim on a household contents insurance (Hausratversicherung) with one entry per item."""

from __future__ import annotations

import re

from ...fields import COUNT, Field, Portal, Step, Values, date, iban, number, plz

MOST_ITEMS = 4
POLICE = ("Einbruchdiebstahl", "Fahrraddiebstahl")
"""Kinds of damage that have to be reported to the police."""


def _contract(value: str) -> str | None:
    if re.fullmatch(r"HR-\d{6}", value):
        return None
    return "Die Vertragsnummer hat die Form HR-123456."


def _pdf(value: str) -> str | None:
    return None if value.lower().endswith(".pdf") else "Bitte laden Sie eine PDF-Datei hoch."


def _reported(values: Values) -> tuple[str, str] | None:
    if values.get("schadenart") in POLICE and values.get("polizei") != "Ja":
        return "polizei", "Ein Diebstahl muss zuerst bei der Polizei angezeigt werden."
    return None


def _total(values: Values) -> dict[str, str]:
    items = range(1, int(values.get(COUNT, "1")) + 1)
    return {"Gesamtschaden": f"{sum(int(values[f'ding{n}_wert']) for n in items)} EUR"}


def _item(n: int) -> tuple[Field, ...]:
    return (
        Field(f"ding{n}_name", f"Gegenstand {n}: Bezeichnung", group=n),
        Field(f"ding{n}_jahr", f"Gegenstand {n}: Kaufjahr", rule=number(1980, 2027), group=n),
        Field(
            f"ding{n}_wert",
            f"Gegenstand {n}: Kaufpreis in Euro",
            rule=number(1, 50_000),
            hint="ganze Euro",
            group=n,
        ),
    )


PORTAL = Portal(
    name="hausrat",
    organisation="Hausratschutz Musterland",
    title="Schaden melden",
    submit_label="Schadenmeldung einreichen",
    done_text="Ihre Schadenmeldung ist eingegangen.",
    extra=_total,
    steps=(
        Step(
            "Vertrag",
            (
                Field("vertragsnummer", "Vertragsnummer", rule=_contract, hint="HR- und 6 Ziffern"),
                Field("vorname", "Vorname"),
                Field("nachname", "Nachname", other_labels=("Familienname",)),
                Field("strasse", "Straße und Hausnummer"),
                Field("plz", "PLZ", rule=plz, other_labels=("Postleitzahl",)),
                Field("ort", "Ort"),
            ),
        ),
        Step(
            "Schaden",
            (
                Field(
                    "schadenart",
                    "Art des Schadens",
                    "select",
                    ("Leitungswasser", "Feuer", "Sturm oder Hagel", *POLICE),
                    other_labels=("Was ist passiert?",),
                ),
                Field(
                    "schadendatum",
                    "Tag des Schadens",
                    rule=date,
                    hint="TT.MM.JJJJ",
                    other_labels=("Schadendatum",),
                ),
                Field(
                    "polizei",
                    "Haben Sie den Schaden der Polizei gemeldet?",
                    "radio",
                    ("Ja", "Nein"),
                ),
                Field("aktenzeichen", "Aktenzeichen der Polizei", show_if=("polizei", "Ja")),
            ),
            check=_reported,
        ),
        Step(
            "Beschädigte oder gestohlene Gegenstände",
            tuple(f for n in range(1, MOST_ITEMS + 1) for f in _item(n)),
            repeats="Weiteren Gegenstand hinzufügen",
            most=MOST_ITEMS,
        ),
        Step(
            "Beleg und Auszahlung",
            (
                Field("beleg", "Rechnungen (PDF)", "file", rule=_pdf),
                Field("iban", "IBAN", rule=iban),
            ),
        ),
    ),
)
