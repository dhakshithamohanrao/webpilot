"""Address registration (Anmeldung), modelled on German residents' offices."""

from __future__ import annotations

from evals.de_forms.fields import Field, Portal, Step, date, plz

YES_NO = ("Ja", "Nein")

PORTAL = Portal(
    name="anmeldung",
    organisation="Bürgeramt Musterstadt",
    title="Anmeldung einer Wohnung",
    submit_label="Verbindlich absenden",
    done_text="Ihre Anmeldung ist eingegangen.",
    steps=(
        Step(
            "Persönliche Daten",
            (
                Field("vorname", "Vorname", other_labels=("Vorname(n)",)),
                Field("nachname", "Nachname", other_labels=("Familienname",)),
                Field("geburtsdatum", "Geburtsdatum", rule=date, hint="TT.MM.JJJJ"),
                Field("geburtsort", "Geburtsort"),
                Field(
                    "familienstand",
                    "Familienstand",
                    "select",
                    ("ledig", "verheiratet", "geschieden", "verwitwet"),
                ),
                Field("staatsangehoerigkeit", "Staatsangehörigkeit", hint="zum Beispiel: deutsch"),
            ),
        ),
        Step(
            "Neue Wohnung",
            (
                Field(
                    "strasse", "Straße und Hausnummer", other_labels=("Anschrift (Straße, Nr.)",)
                ),
                Field("plz", "PLZ", rule=plz, other_labels=("Postleitzahl",)),
                Field("ort", "Ort", other_labels=("Wohnort",)),
                Field(
                    "einzugsdatum",
                    "Einzugsdatum",
                    rule=date,
                    hint="TT.MM.JJJJ",
                    other_labels=("Tag des Einzugs",),
                ),
                Field(
                    "wohnungsart",
                    "Art der Wohnung",
                    "radio",
                    ("alleinige Wohnung", "Hauptwohnung", "Nebenwohnung"),
                ),
            ),
        ),
        Step(
            "Bisherige Wohnung",
            (
                Field(
                    "zuzug_ausland",
                    "Ziehen Sie aus dem Ausland zu?",
                    "radio",
                    YES_NO,
                ),
                Field("alt_land", "Bisheriges Land", show_if=("zuzug_ausland", "Ja")),
                Field(
                    "alt_strasse",
                    "Bisherige Straße und Hausnummer",
                    show_if=("zuzug_ausland", "Nein"),
                ),
                Field("alt_plz", "Bisherige PLZ", rule=plz, show_if=("zuzug_ausland", "Nein")),
                Field("alt_ort", "Bisheriger Ort", show_if=("zuzug_ausland", "Nein")),
            ),
        ),
    ),
)
