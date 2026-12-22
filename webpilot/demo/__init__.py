"""A practice form and a fixed script for it, to see the browser at work without an API key."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from webpilot.actions.schema import Click, Finish, Select, Type
from webpilot.models.scripted import ScriptedModel, Step, find

FORM = Path(__file__).with_name("anmeldung.html")
GOAL = (
    "Melde Sara Beispiel an: geboren am 14.03.1996, neue Adresse Musterweg 5, "
    "80331 München, Einzug am 01.02.2027, ledig, keine weiteren Personen."
)


def _type(label: str, text: str) -> Step:
    return lambda page: Type(
        element_id=find(page, label, "textbox"), text=text, reason=f"Fill in {label}."
    )


def _click(label: str) -> Step:
    return lambda page: Click(element_id=find(page, label), reason=f"Press {label}.")


def _steps() -> Iterator[Step]:
    yield _click("Nur notwendige")
    yield _type("Vorname", "Sara")
    yield _type("Nachname", "Beispiel")
    yield _type("Geburtsdatum", "14.03.1996")
    yield lambda page: Select(
        element_id=find(page, "Familienstand"), option="ledig", reason="Choose the status."
    )
    yield _click("Weiter")
    yield _type("Straße", "Musterweg 5")
    yield _type("PLZ", "8033")  # one digit short on purpose, to show the correction
    yield _type("Ort", "München")
    yield _type("Einzugsdatum", "01.02.2027")
    yield _click("Weiter")
    yield _type("PLZ", "80331")
    yield _click("Weiter")
    yield _click("Ich versichere")
    yield lambda _: Finish(
        summary="The form is filled in and waiting on the review page. Nothing was submitted.",
        success=True,
        reason="The review page shows every value.",
    )


def scripted_model() -> ScriptedModel:
    return ScriptedModel(_steps())
