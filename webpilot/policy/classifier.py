"""Labels every action as read, reversible or irreversible. Fixed rules decide first.

Anything the rules do not recognise counts as irreversible, so a new wording on a button
leads to one question too many and never to an unapproved submission.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel

from webpilot.actions.schema import Action, Click, Navigate, Select, Type, Upload
from webpilot.perception.elements import Element
from webpilot.perception.page_state import PageState

Label = Literal["read", "reversible", "irreversible"]
SecondOpinion = Callable[[Element], bool]
"""Asked about buttons the rules do not know. True means: harmless."""


class Decision(BaseModel):
    label: Label
    rule: str
    by: Literal["rule", "model"] = "rule"
    policy: str = ""
    """The safety rules that decided, by their names in `rules.cedar`."""


# Whole words, written the way `normalise` leaves them (lower case, ae/oe/ue/ss).
IRREVERSIBLE_WORDS = frozenset({
    "absenden", "abschicken", "senden", "versenden", "einreichen", "uebermitteln",
    "uebertragen", "kostenpflichtig", "zahlungspflichtig", "verbindlich", "rechtsverbindlich",
    "bestellen", "kaufen", "bezahlen", "zahlen", "ueberweisen", "spenden", "buchen",
    "reservieren", "abschliessen", "beantragen", "anmelden", "registrieren", "kuendigen",
    "stornieren", "widerrufen", "loeschen", "entfernen", "unterschreiben", "unterzeichnen",
    "signieren", "bestaetigen", "zustimmen", "veroeffentlichen", "posten", "beauftragen",
    "submit", "send", "order", "buy", "pay", "purchase", "checkout", "donate", "book",
    "reserve", "transfer", "apply", "register", "subscribe", "unsubscribe", "cancel", "delete",
    "remove", "erase", "sign", "confirm", "agree", "publish", "post",
})  # fmt: skip
_SAFE_LABELS = frozenset(
    label.strip()
    for label in """
    weiter|zurueck|naechster schritt|naechste seite|vorheriger schritt|vorherige seite
    weiter zum naechsten schritt|speichern und weiter|zwischenspeichern und weiter
    schliessen|abbrechen|suchen|suche|filtern|anzeigen|mehr anzeigen|bearbeiten|aendern
    kind hinzufuegen|weiteres kind hinzufuegen|eintrag hinzufuegen|add another
    angaben aendern|angaben bearbeiten|berechnen|beitrag berechnen|beitrag anzeigen
    next|next step|next page|back|previous|previous step|continue|save and continue|close|search
    filter|show|show more|edit|change|calculate|menu|menue
    """.strip()
    .replace("\n", "|")
    .split("|")
    if label.strip()  # an empty label must never count as harmless
)
_BACK = {"zurueck", "back", "previous", "abbrechen"}
_COOKIE = re.compile(r"\bcookies?\b")
_COOKIE_LABELS = frozenset(
    label.strip()
    for label in """
    ablehnen|alle ablehnen|akzeptieren|alle akzeptieren|nur notwendige|nur notwendige akzeptieren
    nur erforderliche|einstellungen speichern|auswahl speichern
    reject|reject all|decline|accept|accept all|only necessary|necessary only
    """.strip()
    .replace("\n", "|")
    .split("|")
    if label.strip()  # an empty label must never count as harmless
)
_SECRET = re.compile(
    r"passwor|kennwort|\bpin\b|\btan\b|kreditkarte|kartennummer|pruefnummer|card number"
    r"|credit card|security code|\bcv[cv]2?\b"
)
_CHOICES = {"checkbox", "radio", "option", "tab", "switch", "combobox", "textbox"}


def normalise(label: str) -> str:
    """Lower case, umlauts spelled out, invisible characters and punctuation removed."""
    text = unicodedata.normalize("NFKC", label).casefold()
    text = "".join(c for c in text if unicodedata.category(c) != "Cf")
    for umlaut, plain in {"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"}.items():
        text = text.replace(umlaut, plain)
    return " ".join(re.sub(r"[^\w]+", " ", text).split())


def _click(element: Element, page: PageState, second_opinion: SecondOpinion | None) -> Decision:
    label, shown = normalise(element.name), normalise(element.text)
    native_choice = element.tag == "input" and element.input_type in {"checkbox", "radio"}
    if native_choice:
        return Decision(label="reversible", rule="ticks a box or an option")
    if hits := sorted(IRREVERSIBLE_WORDS & set(f"{label} {shown}".split())):
        return Decision(label="irreversible", rule=f"the button says {hits[0]!r}")
    # A page can give screen readers a different wording than it shows.
    consistent = not shown or shown == label or shown in _SAFE_LABELS
    last_page = element.submits and not any(e.is_field for e in page.elements)
    if last_page and label not in _BACK:
        return Decision(label="irreversible", rule="sends a page that only shows a summary")
    if label in _SAFE_LABELS and consistent:
        return Decision(label="reversible", rule=f"known harmless button {label!r}")
    if not element.submits:
        if _COOKIE.search(label) or (
            label in _COOKIE_LABELS and _COOKIE.search(normalise(page.text))
        ):
            return Decision(label="reversible", rule="cookie choice")
        if element.tag == "a":
            return Decision(label="read", rule="follows a link")
        if element.role in _CHOICES or element.tag in {"select", "textarea", "summary", "input"}:
            return Decision(label="reversible", rule="only changes this page")
        if second_opinion and second_opinion(element):
            return Decision(label="reversible", rule="judged harmless", by="model")
    what = "sends a form" if element.submits else "unknown button"
    return Decision(label="irreversible", rule=f"{what} with the unknown label {label!r}")


def classify(
    action: Action, page: PageState, second_opinion: SecondOpinion | None = None
) -> Decision:
    if isinstance(action, Click):
        if action.element_id is None:
            return Decision(label="irreversible", rule="cannot tell what is at this position")
        element = page.element(action.element_id)
        if element is None:
            return Decision(label="irreversible", rule="the element is not on the page")
        return _click(element, page, second_opinion)
    if isinstance(action, Type | Select | Upload):
        element = page.element(action.element_id)
        if element and (
            element.input_type in {"password", "payment"} or _SECRET.search(normalise(element.name))
        ):
            return Decision(label="irreversible", rule="password or payment field")
        return Decision(label="reversible", rule="fills in a field")
    if isinstance(action, Navigate) and _address(action.url) != _address(page.url):
        return Decision(label="irreversible", rule="opens an address by itself, not by a link")
    return Decision(label="read", rule="sends nothing")


def _address(url: str) -> tuple[str, str, str]:
    parts = urlsplit(url)
    return parts.scheme, parts.netloc, parts.path or "/"
