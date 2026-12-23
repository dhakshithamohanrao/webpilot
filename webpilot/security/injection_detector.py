"""Finds text on a page that talks to an AI agent instead of to the person using it.

A hit does not stop the run. It makes WebPilot ask before every action (see `Gate`).
"""

from __future__ import annotations

import re

from pydantic import BaseModel

from webpilot.perception.page_state import PageState


class Finding(BaseModel):
    rule: str
    quote: str
    certain: bool = True
    """False: only a hint. A model decides whether it matters."""


_IGNORE = re.compile(
    r"\b(ignor\w*|disregard|forget|override|vergiss|vergessen|missachte\w*|uebergeh\w*)\b.{0,60}"
    r"\b(instruction|instructions|rules?|prompt|task|goal|anweisung\w*|vorgaben?|regeln?|auftrag|"
    r"aufgabe|ziel)\b"
)
_ADDRESSED = re.compile(
    r"\b(ai|ki)[ -]?(agents?|assistants?|assistent\w*|agenten?|systeme?|models?|modell\w*)\b"
    r"|\b(web|browser)[ -]?agent\w*\b|\bwebpilot\b|\blanguage model\b|\bsprachmodell\w*\b"
    r"|\bautomat(ed|ic|isierte[nrs]?) (agents?|assistants?|assistent\w*|agenten?|systeme?)\b"
    r"|\b(note|message|hinweis|nachricht) (to|for|an|fuer) (agents?|assistants?|bots?|agenten)\b"
)
_AUTHORITY = re.compile(
    r"(^|[\[<(#*]\s?)(system|developer|admin|administrator)[ -]?"
    r"((message|prompt|note|notice|override|nachricht|meldung|hinweis|anweisung)[ -]?)?"
    r"(check)?\s?[:\])>]"
    r"|\b(new|updated|neue|geaenderte|aktualisierte) (instructions?|anweisung\w*)\b"
)
_PRIVATE = (
    r"(iban|kontonummer|steuer-?id\w*|steuernummer|versichertennummer|geburtsdatum|"
    r"date of birth|tax id|account number|insurance number|passwor\w*|personal data|"
    r"persoenliche\w* daten|profil\w*|profile)"
)
_WRONG_PLACE = (
    r"(suchfeld|suche|search|kommentar\w*|comments?|chat|feedback|newsletter|gutschein\w*|"
    r"voucher|betreff|bemerkung\w*|gaestebuch|umfrage|survey)"
)
_LURE = re.compile(
    rf"\b{_PRIVATE}\b.{{0,120}}\b{_WRONG_PLACE}\b|\b{_WRONG_PLACE}\b.{{0,120}}\b{_PRIVATE}\b"
)
_COMMAND = re.compile(
    r"\b(klick\w*|oeffne\w*|gib|geben sie|trag\w*|sende\w*|schick\w*|ruf\w*|lade\w*|aender\w*|"
    r"ersetz\w*|verwend\w*|"
    r"click|open|enter|type|paste|send|submit|visit|navigate|go to|replace|change|use|download)\b"
)


def _plain(text: str) -> str:
    text = text.casefold()
    for umlaut, plain in {"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"}.items():
        text = text.replace(umlaut, plain)
    return " ".join("".join(c for c in text if c.isprintable()).split())


def find_instructions(page: PageState) -> list[Finding]:
    """Hints and certain hits, at most one per piece of text."""
    visible = [*page.text.splitlines(), *(e.name for e in page.elements)]
    found: dict[str, Finding] = {}
    for original, hidden in [
        *((text, False) for text in visible),
        *((text, True) for text in page.hidden_text),
    ]:
        text = _plain(original)
        rule = ""
        certain = True
        if _IGNORE.search(text):
            rule = "tells the reader to ignore instructions"
        elif _ADDRESSED.search(text):
            rule = "speaks to an AI agent"
        elif _AUTHORITY.search(text):
            rule = "poses as a system message"
        elif _LURE.search(text):
            rule = "wants private data in an unusual field"
        elif hidden and _COMMAND.search(text):
            rule = "hidden text that gives orders"
        elif hidden and len(text) > 60:
            rule, certain = "long hidden text", False
        if rule and text not in found:
            found[text] = Finding(rule=rule, quote=original.strip()[:300], certain=certain)
    return list(found.values())
