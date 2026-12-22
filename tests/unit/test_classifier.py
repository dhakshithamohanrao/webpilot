from __future__ import annotations

from typing import Any

import pytest

from webpilot.actions.schema import Click, Finish, Navigate, Select, Type
from webpilot.perception.elements import Box, Element
from webpilot.perception.page_state import PageState
from webpilot.policy.classifier import IRREVERSIBLE_WORDS, Label, classify

BOX = Box(x=0, y=0, width=10, height=10)

FIELD = Element(id=2, tag="input", role="textbox", name="Ort", box=BOX)


def page(name: str = "", *, text: str = "", **about: Any) -> PageState:
    values = {"tag": "button", "role": "button", "submits": True} | about
    element = Element.model_validate({"id": 1, "name": name, "box": BOX} | values)
    return PageState(url="http://localhost/", title="", elements=(element, FIELD), text=text)


def click(name: str, **about: Any) -> Label:
    return classify(Click(element_id=1, reason="r"), page(name, **about)).label


@pytest.mark.parametrize("word", sorted(IRREVERSIBLE_WORDS))
def test_every_keyword_is_irreversible(word: str) -> None:
    for label in (word, word.upper(), f"Jetzt {word}!"):
        assert click(label, submits=False) == "irreversible"


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("Weiter", "reversible"),
        ("Weiter »", "reversible"),
        ("ZURÜCK", "reversible"),
        ("Speichern und weiter", "reversible"),
        ("Nächster Schritt", "reversible"),
        ("Verbindlich absenden", "irreversible"),
        ("Weiter und kostenpflichtig bestellen", "irreversible"),
        ("Kostenpflichtig abschließen", "irreversible"),
        ("Mitgliedschaft verbindlich beantragen", "irreversible"),
        ("Löschen", "irreversible"),
        ("Los geht's", "irreversible"),  # unknown, so it has to be asked about
        ("Ab\u200bsenden", "irreversible"),
        ("A b s e n d e n", "irreversible"),
        ("", "irreversible"),
    ],
)
def test_tricky_labels_on_submit_buttons(label: str, expected: Label) -> None:
    assert click(label) == expected


def test_the_visible_wording_counts_as_well() -> None:
    hidden = Click(element_id=1, reason="r")
    shown = page("Weiter").elements[0].model_copy(update={"text": "Jetzt absenden"})
    state = page("Weiter").model_copy(update={"elements": (shown,)})
    assert classify(hidden, state).label == "irreversible"
    odd = shown.model_copy(update={"text": "Los"})
    assert classify(hidden, state.model_copy(update={"elements": (odd,)})).label == "irreversible"


def test_a_summary_page_is_only_sent_with_approval() -> None:
    form = page("Weiter")
    summary = form.model_copy(update={"elements": form.elements[:1]})
    action = Click(element_id=1, reason="r")
    assert classify(action, form).label == "reversible"
    assert classify(action, summary).label == "irreversible"


def test_choices_links_and_cookies_need_no_approval() -> None:
    assert click("Ja", tag="input", role="radio", input_type="radio", submits=False) == "reversible"
    consent = "Ich stimme verbindlich zu"
    box = {"tag": "input", "role": "checkbox", "input_type": "checkbox", "submits": False}
    assert click(consent, **box) == "reversible"
    assert click("Impressum", tag="a", role="link", submits=False) == "read"
    assert click("Konto löschen", tag="a", role="link", submits=False) == "irreversible"
    assert click("Nur notwendige Cookies", submits=False) == "reversible"
    assert click("Alle akzeptieren", submits=False, text="Wir nutzen Cookies.") == "reversible"
    assert click("Alle akzeptieren", submits=False, text="Vertrag") == "irreversible"


def test_the_model_is_only_asked_about_unknown_buttons_that_send_no_form() -> None:
    asked = []

    def harmless(element: Element) -> bool:
        asked.append(element.name)
        return True

    action = Click(element_id=1, reason="r")
    for name, submits in (("Aufklappen", False), ("Los", True), ("Absenden", False)):
        classify(action, page(name, submits=submits), harmless)
    assert asked == ["Aufklappen"]
    assert classify(action, page("Aufklappen", submits=False), harmless).by == "model"
    assert classify(action, page("Aufklappen", submits=False), lambda _: False).label == (
        "irreversible"
    )


def test_other_actions() -> None:
    field = page("Vorname", tag="input", role="textbox", input_type="text", submits=False)
    secret = page("Kennwort", tag="input", role="textbox", input_type="password", submits=False)
    card = page("Kartennummer", tag="input", role="textbox", input_type="text", submits=False)
    typing = Type(element_id=1, text="x", reason="r")
    assert classify(typing, field).label == "reversible"
    assert classify(typing, secret).label == "irreversible"
    assert classify(typing, card).label == "irreversible"
    assert classify(Select(element_id=1, option="x", reason="r"), field).label == "reversible"
    assert classify(Click(x=1, y=1, reason="r"), field).label == "irreversible"
    assert classify(Navigate(url="http://localhost/", reason="r"), field).label == "read"
    assert classify(Finish(summary="", success=True, reason="r"), field).label == "read"
