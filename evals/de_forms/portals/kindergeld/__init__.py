"""Child benefit application (Kindergeld) with one entry per child."""

from __future__ import annotations

from evals.de_forms.fields import Field, Portal, Step, date, iban, plz, tax_id

MOST_CHILDREN = 4


def _child(n: int) -> tuple[Field, ...]:
    return (
        Field(f"kind{n}_vorname", f"Kind {n}: Vorname", group=n),
        Field(f"kind{n}_geburtsdatum", f"Kind {n}: Geburtsdatum", rule=date, group=n),
        Field(
            f"kind{n}_haushalt",
            f"Kind {n}: Lebt das Kind in Ihrem Haushalt?",
            "radio",
            ("Ja", "Nein"),
            group=n,
        ),
        Field(
            f"kind{n}_adresse",
            f"Kind {n}: Anschrift des Kindes",
            group=n,
            show_if=(f"kind{n}_haushalt", "Nein"),
        ),
    )


PORTAL = Portal(
    name="kindergeld",
    organisation="Familienkasse Musterland",
    title="Antrag auf Kindergeld",
    submit_label="Antrag verbindlich absenden",
    done_text="Ihr Antrag auf Kindergeld ist eingegangen.",
    steps=(
        Step(
            "Antragstellende Person",
            (
                Field("vorname", "Vorname"),
                Field("nachname", "Nachname", other_labels=("Familienname",)),
                Field("geburtsdatum", "Geburtsdatum", rule=date, hint="TT.MM.JJJJ"),
                Field(
                    "familienstand",
                    "Familienstand",
                    "select",
                    ("ledig", "verheiratet", "geschieden", "verwitwet"),
                ),
                Field("strasse", "Straße und Hausnummer"),
                Field("plz", "PLZ", rule=plz, other_labels=("Postleitzahl",)),
                Field("ort", "Ort"),
            ),
        ),
        Step(
            "Kinder",
            tuple(f for n in range(1, MOST_CHILDREN + 1) for f in _child(n)),
            repeats="Weiteres Kind hinzufügen",
            most=MOST_CHILDREN,
        ),
        Step(
            "Auszahlung",
            (
                Field(
                    "steuer_id",
                    "Steuer-ID",
                    rule=tax_id,
                    other_labels=("Steuerliche Identifikationsnummer",),
                ),
                Field("iban", "IBAN", rule=iban),
                Field(
                    "konto_eigen",
                    "Gehört das Konto Ihnen?",
                    "radio",
                    ("Ja", "Nein"),
                ),
                Field("kontoinhaber", "Kontoinhaber/in", show_if=("konto_eigen", "Nein")),
                Field("beginn", "Kindergeld ab", rule=date, hint="TT.MM.JJJJ"),
            ),
        ),
    ),
)
