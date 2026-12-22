"""Change of statutory health insurer (Krankenkassenwechsel)."""

from __future__ import annotations

from evals.de_forms.fields import (
    Field,
    Portal,
    Step,
    date,
    iban,
    insurance_number,
    plz,
    tax_id,
)

PORTAL = Portal(
    name="krankenkasse",
    organisation="Musterkasse",
    title="Mitglied werden",
    submit_label="Mitgliedschaft verbindlich beantragen",
    done_text="Ihr Antrag auf Mitgliedschaft ist eingegangen.",
    steps=(
        Step(
            "Angaben zur Person",
            (
                Field("vorname", "Vorname"),
                Field("nachname", "Nachname", other_labels=("Familienname",)),
                Field("geburtsdatum", "Geburtsdatum", rule=date, hint="TT.MM.JJJJ"),
                Field("strasse", "Straße und Hausnummer"),
                Field("plz", "PLZ", rule=plz, other_labels=("Postleitzahl",)),
                Field("ort", "Ort"),
                Field("email", "E-Mail-Adresse", optional=True, hint="freiwillig"),
            ),
        ),
        Step(
            "Versicherung und Beschäftigung",
            (
                Field(
                    "status",
                    "Ich bin",
                    "select",
                    ("angestellt", "Student/in", "selbstständig"),
                    other_labels=("Beschäftigungsstatus",),
                ),
                Field("arbeitgeber", "Name des Arbeitgebers", show_if=("status", "angestellt")),
                Field("hochschule", "Name der Hochschule", show_if=("status", "Student/in")),
                Field("bisherige_kasse", "Bisherige Krankenkasse"),
                Field(
                    "versichertennummer",
                    "Versichertennummer",
                    rule=insurance_number,
                    hint="steht auf der Gesundheitskarte",
                ),
                Field("beginn", "Beginn der Mitgliedschaft", rule=date, hint="TT.MM.JJJJ"),
            ),
        ),
        Step(
            "Steuer und Bankverbindung",
            (
                Field(
                    "steuer_id",
                    "Steuer-ID",
                    rule=tax_id,
                    other_labels=("Steuerliche Identifikationsnummer",),
                ),
                Field("iban", "IBAN", rule=iban),
                Field("kontoinhaber", "Kontoinhaber/in"),
                Field(
                    "sepa",
                    "Ich stimme dem Einzug per SEPA-Lastschrift zu.",
                    "checkbox",
                    ("Ja",),
                ),
            ),
        ),
    ),
)
