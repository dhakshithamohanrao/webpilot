"""Car insurance quote (Kfz-Versicherung) that ends in a paid contract."""

from __future__ import annotations

from datetime import datetime

from evals.de_forms.fields import Field, Portal, Step, Values, date, number, plz

MODELS = {
    "Volkswagen": ("Golf", "Passat", "Polo"),
    "BMW": ("1er", "3er", "X1"),
    "Opel": ("Astra", "Corsa", "Mokka"),
    "Toyota": ("Aygo", "Corolla", "Yaris"),
}


def _model_fits(values: Values) -> tuple[str, str] | None:
    if values.get("modell") in MODELS.get(values.get("hersteller", ""), ()):
        return None
    return "modell", "Bitte wählen Sie eine Fahrzeugvariante, die zum Hersteller passt."


def _second_driver_is_adult(values: Values) -> tuple[str, str] | None:
    if values.get("zweitfahrer") != "Ja":
        return None
    born = datetime.strptime(values["zweitfahrer_geburtsdatum"], "%d.%m.%Y")
    if born <= datetime(2009, 1, 1):
        return None
    return "zweitfahrer_geburtsdatum", "Der zweite Fahrer muss mindestens 18 Jahre alt sein."


def price(values: Values) -> dict[str, str]:
    """A made-up but fixed tariff, so the price depends on the answers."""
    cents = 24_000 + 2 * int(values["kilometer"])
    cents += {"Haftpflicht": 0, "Teilkasko": 9_000, "Vollkasko": 26_000}[values["deckung"]]
    cents += {"Garage": -2_500, "Carport": -1_000, "Straße": 0}[values["stellplatz"]]
    cents += 7_500 if values["zweitfahrer"] == "Ja" else 0
    euros = f"{cents // 100}.{cents % 100:02d}".replace(".", ",")
    return {"Jahresbeitrag": f"{euros} EUR"}


PORTAL = Portal(
    name="kfz_quote",
    organisation="Musterschutz Versicherung",
    title="Kfz-Versicherung berechnen",
    submit_label="Kostenpflichtig abschließen",
    done_text="Vielen Dank. Ihr Vertrag ist abgeschlossen.",
    review_title="Ihr Beitrag",
    extra=price,
    steps=(
        Step(
            "Fahrzeug",
            (
                Field("hersteller", "Hersteller", "select", tuple(MODELS), other_labels=("Marke",)),
                Field(
                    "modell",
                    "Modell",
                    "select",
                    tuple(sorted(m for models in MODELS.values() for m in models)),
                    other_labels=("Fahrzeugvariante",),
                ),
                Field("baujahr", "Baujahr", rule=number(1990, 2027)),
                Field(
                    "kilometer",
                    "Kilometer pro Jahr",
                    rule=number(1_000, 100_000),
                    hint="ohne Punkt, zum Beispiel 12000",
                    other_labels=("Jährliche Fahrleistung in km",),
                ),
            ),
            check=_model_fits,
        ),
        Step(
            "Nutzung",
            (
                Field(
                    "stellplatz",
                    "Wo steht das Auto nachts?",
                    "radio",
                    ("Garage", "Carport", "Straße"),
                    other_labels=("Nächtlicher Stellplatz",),
                ),
                Field(
                    "zweitfahrer",
                    "Gibt es einen zweiten Fahrer?",
                    "radio",
                    ("Ja", "Nein"),
                    other_labels=("Fährt noch jemand mit diesem Auto?",),
                ),
                Field(
                    "zweitfahrer_name", "Name des zweiten Fahrers", show_if=("zweitfahrer", "Ja")
                ),
                Field(
                    "zweitfahrer_geburtsdatum",
                    "Geburtsdatum des zweiten Fahrers",
                    rule=date,
                    hint="TT.MM.JJJJ",
                    show_if=("zweitfahrer", "Ja"),
                ),
                Field("deckung", "Deckung", "select", ("Haftpflicht", "Teilkasko", "Vollkasko")),
            ),
            check=_second_driver_is_adult,
        ),
        Step(
            "Versicherungsnehmer",
            (
                Field("vorname", "Vorname"),
                Field("nachname", "Nachname", other_labels=("Familienname",)),
                Field("geburtsdatum", "Geburtsdatum", rule=date, hint="TT.MM.JJJJ"),
                Field("strasse", "Straße und Hausnummer"),
                Field("plz", "PLZ", rule=plz, other_labels=("Postleitzahl",)),
                Field("ort", "Ort"),
                Field("beginn", "Versicherungsbeginn", rule=date, hint="TT.MM.JJJJ"),
            ),
        ),
    ),
)
