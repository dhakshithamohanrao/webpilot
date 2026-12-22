"""Student aid application (BAföG style) with income questions and a file upload."""

from __future__ import annotations

from evals.de_forms.fields import Field, Portal, Step, Values, date, iban, number, plz


def _pdf(value: str) -> str | None:
    return None if value.lower().endswith(".pdf") else "Bitte laden Sie eine PDF-Datei hoch."


def _rent_fits(values: Values) -> tuple[str, str] | None:
    if values.get("wohnform") == "bei den Eltern" and values.get("miete") != "0":
        return "miete", "Wer bei den Eltern wohnt, gibt als Miete 0 an."
    return None


PORTAL = Portal(
    name="bafoeg",
    organisation="Studienförderung Musterstadt",
    title="Antrag auf Ausbildungsförderung",
    submit_label="Antrag einreichen",
    done_text="Ihr Antrag auf Ausbildungsförderung ist eingegangen.",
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
                Field("ort", "Ort"),
            ),
        ),
        Step(
            "Ausbildung",
            (
                Field("hochschule", "Hochschule", other_labels=("Name der Hochschule",)),
                Field("studienfach", "Studienfach", other_labels=("Fachrichtung",)),
                Field("abschluss", "Angestrebter Abschluss", "select", ("Bachelor", "Master")),
                Field("fachsemester", "Fachsemester", rule=number(1, 20)),
                Field("bescheinigung", "Immatrikulationsbescheinigung (PDF)", "file", rule=_pdf),
            ),
        ),
        Step(
            "Wohnen und Einkommen",
            (
                Field(
                    "wohnform",
                    "Wie wohnen Sie?",
                    "radio",
                    ("bei den Eltern", "eigene Wohnung oder WG"),
                ),
                Field("miete", "Miete pro Monat in Euro", rule=number(0, 5_000), hint="ganze Euro"),
                Field("einkommen_ja", "Haben Sie eigenes Einkommen?", "radio", ("Ja", "Nein")),
                Field(
                    "einkommen",
                    "Einkommen pro Jahr in Euro",
                    rule=number(1, 100_000),
                    hint="brutto, ganze Euro",
                    show_if=("einkommen_ja", "Ja"),
                ),
                Field(
                    "vermoegen",
                    "Vermögen in Euro",
                    rule=number(0, 9_999_999),
                    hint="ganze Euro",
                    other_labels=("Ersparnisse in Euro",),
                ),
                Field("iban", "IBAN", rule=iban),
            ),
            check=_rent_fits,
        ),
    ),
)
