"""Registering as a job seeker (Arbeitsuchendmeldung style)."""

from __future__ import annotations

from datetime import datetime

from ...fields import Field, Portal, Step, Values, date, number, plz


def _dates_fit(values: Values) -> tuple[str, str] | None:
    def day(name: str) -> datetime:
        return datetime.strptime(values[name], "%d.%m.%Y")

    if day("ende") <= day("beschaeftigt_seit"):
        return "ende", "Das Ende muss nach dem Beginn der Beschäftigung liegen."
    if day("kuendigung") > day("ende"):
        return "kuendigung", "Die Kündigung kann nicht nach dem letzten Arbeitstag liegen."
    return None


PORTAL = Portal(
    name="arbeitsuchend",
    organisation="Jobservice Musterstadt",
    title="Arbeitsuchend melden",
    submit_label="Meldung absenden",
    done_text="Ihre Meldung ist eingegangen.",
    steps=(
        Step(
            "Person",
            (
                Field("vorname", "Vorname"),
                Field("nachname", "Nachname", other_labels=("Familienname",)),
                Field("geburtsdatum", "Geburtsdatum", rule=date, hint="TT.MM.JJJJ"),
                Field("staatsangehoerigkeit", "Staatsangehörigkeit", hint="zum Beispiel: deutsch"),
                Field("strasse", "Straße und Hausnummer"),
                Field("plz", "PLZ", rule=plz, other_labels=("Postleitzahl",)),
                Field("ort", "Ort", other_labels=("Wohnort",)),
                Field("email", "E-Mail-Adresse"),
            ),
        ),
        Step(
            "Letzte Beschäftigung",
            (
                Field("arbeitgeber", "Name des Arbeitgebers"),
                Field("taetigkeit", "Letzte Tätigkeit"),
                Field("beschaeftigt_seit", "Beschäftigt seit", rule=date, hint="TT.MM.JJJJ"),
                Field(
                    "grund",
                    "Warum endet die Beschäftigung?",
                    "select",
                    ("Kündigung durch den Arbeitgeber", "eigene Kündigung", "Aufhebungsvertrag"),
                    other_labels=("Grund für das Ende",),
                ),
                Field(
                    "kuendigung",
                    "Datum der Kündigung oder des Vertrags",
                    rule=date,
                    hint="TT.MM.JJJJ",
                ),
                Field(
                    "ende",
                    "Letzter Arbeitstag",
                    rule=date,
                    hint="TT.MM.JJJJ",
                    other_labels=("Ende der Beschäftigung",),
                ),
            ),
            check=_dates_fit,
        ),
        Step(
            "Gesuchte Arbeit",
            (
                Field("gesucht", "Gesuchte Tätigkeit"),
                Field("umfang", "Arbeitszeit", "radio", ("Vollzeit", "Teilzeit")),
                Field(
                    "stunden",
                    "Stunden pro Woche",
                    rule=number(1, 34),
                    show_if=("umfang", "Teilzeit"),
                ),
                Field(
                    "umkreis",
                    "Umkreis in km",
                    rule=number(0, 200),
                    hint="ganze Zahl",
                    other_labels=("Wie weit darf die Arbeit entfernt sein (km)?",),
                ),
                Field("fuehrerschein", "Haben Sie einen Führerschein?", "radio", ("Ja", "Nein")),
            ),
        ),
    ),
)
