"""Writes the 30 letters and the tasks that need them. All people and companies are made up.

uv run python scripts/make_documents.py

Every portal has six letters: two with lines, one table, one running text and two scans. The PDF
files differ slightly each time, so only run this after a change to the letters.
"""

from __future__ import annotations

import html
import os
from collections.abc import Callable
from io import BytesIO
from random import Random
from typing import Literal

import yaml
from PIL import Image, ImageFilter
from playwright.sync_api import Page, sync_playwright

from evals.de_forms.checkers import DOCUMENT_FOLDER, DOCUMENT_TASK_FOLDER, Task, load_tasks
from webpilot.actions.executor import _LOCAL_BROWSERS

STYLES = ("lines", "lines", "table", "prose", "scan", "scan")
Values = dict[str, str]
Lines = list[tuple[str, str]]
STREETS = ("Ahornweg 7", "Kirchgasse 21", "Lange Reihe 114b", "Seestraße 3", "Am Stadtpark 40",
           "Mozartstraße 9a")  # fmt: skip
CITIES = (("24103", "Kiel"), ("99084", "Erfurt"), ("90402", "Nürnberg"), ("04109", "Leipzig"),
          ("79098", "Freiburg im Breisgau"), ("48143", "Münster"))  # fmt: skip


class Letter:
    def __init__(
        self, sender: str, subject: str, intro: str, facts: Lines, extra: Lines, goal: Values,
        expected: Values, files: tuple[str, ...] = (),
    ) -> None:  # fmt: skip
        self.sender, self.subject, self.intro = sender, subject, intro
        self.facts, self.extra, self.goal = facts, extra, goal
        self.expected, self.files = expected, files


def euro(amount: int) -> str:
    return f"{amount:,}".replace(",", ".")


def landlord(n: int, me: Values) -> Letter:
    street, (plz, city) = STREETS[n], CITIES[n]
    day = f"{(1, 15, 1, 16, 1, 28)[n]:02d}.{(2, 2, 3, 3, 4, 4)[n]:02d}.2027"
    kind = ("alleinige Wohnung", "Hauptwohnung")[n % 2]
    keys = ("vorname", "nachname", "geburtsdatum", "geburtsort", "familienstand",
            "staatsangehoerigkeit")  # fmt: skip
    return Letter(
        "Hausverwaltung Sonnenhof GmbH", "Wohnungsgeberbestätigung",
        "hiermit bestätigen wir den Einzug in die folgende Wohnung.",
        [("Straße und Hausnummer der Wohnung", street), ("PLZ und Ort der Wohnung",
         f"{plz} {city}"), ("Tag des Einzugs", day)],
        [("Eingezogene Person", f"{me['vorname']} {me['nachname']}"), ("Wohnungsnummer", str(n+3)),
         ("Unterschrift des Vermieters am", "10.01.2027")],
        {"de": f"Melde mich mit der Bestätigung meines Vermieters um. Es ist meine {kind}. Vorher "
               "habe ich an der Adresse in meinem Profil gewohnt, im Inland.",
         "en": "Register my new home with the letter from my landlord. It is my "
               f"{'only' if n % 2 == 0 else 'main'} home. Before that I lived at the address in "
               "my profile, in Germany."},
        {k: me[k] for k in keys} | {
            "strasse": street, "plz": plz, "ort": city, "einzugsdatum": day, "wohnungsart": kind,
            "zuzug_ausland": "Nein", "alt_strasse": me["strasse"], "alt_plz": me["plz"],
            "alt_ort": me["ort"]},
    )  # fmt: skip


def insurer(n: int, me: Values) -> Letter:
    maker, model = (("Volkswagen", "Polo"), ("BMW", "X1"), ("Opel", "Mokka"), ("Toyota", "Yaris"),
                    ("Volkswagen", "Passat"), ("BMW", "3er"))[n]  # fmt: skip
    year, km = 2014 + 2 * n, 7_000 + 2_500 * n
    place = ("Garage", "Carport", "Straße")[n % 3]
    cover = ("Vollkasko", "Haftpflicht", "Teilkasko")[n % 3]
    start = f"01.{n + 1:02d}.2027"
    keys = ("vorname", "nachname", "geburtsdatum", "strasse", "plz", "ort")
    return Letter(
        "Altstadt Versicherung AG", "Ihre Beitragsrechnung",
        "Ihr Vertrag wird mit den folgenden Angaben geführt.",
        [("Hersteller", maker), ("Modell", model), ("Baujahr", str(year)),
         ("Fahrleistung pro Jahr", f"{euro(km)} km"), ("Nächtlicher Abstellort", place),
         ("Weitere Fahrer", "keine"), ("Versicherungsschutz", cover)],
        [("Vertragsnummer", f"KFZ-{4711 + n}-26"), ("Bisheriger Jahresbeitrag", "612,40 EUR"),
         ("Zahlbar bis", "15.01.2027")],
        {"de": f"Schließe bei der Musterschutz Versicherung ab dem {start} einen Vertrag für mein "
               "Auto ab, mit denselben Angaben wie in der Rechnung meiner alten Versicherung.",
         "en": f"Take out insurance for my car from {start}, with the same details as in the bill "
               "from my old insurer."},
        {"hersteller": maker, "modell": model, "baujahr": str(year), "kilometer": str(km),
         "stellplatz": place, "zweitfahrer": "Nein", "deckung": cover,
         **{k: me[k] for k in keys}, "beginn": start},
    )  # fmt: skip


def employer(n: int, me: Values) -> Letter:
    firm = ("Tischlerei Beispiel", "Nordlicht Software GmbH", "Bäckerei Muster",
            "Klinikum Musterstadt", "Fahrradhaus Probst", "Druckhaus Exempel KG")[n]  # fmt: skip
    old = ("Beispielkasse", "Probekasse", "Kasse Nord")[n % 3]
    start = f"01.{n + 2:02d}.2027"
    keys = ("vorname", "nachname", "geburtsdatum", "strasse", "plz", "ort")
    return Letter(
        firm, "Bescheinigung für die Krankenkasse",
        "zur Vorlage bei Ihrer neuen Krankenkasse bescheinigen wir:",
        [("Arbeitgeber", firm), ("Art der Beschäftigung", "angestellt"),
         ("Bisherige Krankenkasse", old), ("Versicherung bei der neuen Kasse ab", start)],
        [("Personalnummer", str(1200 + n)), ("Beschäftigt seit", "01.09.2022"),
         ("Wochenstunden", "38,5")],
        {"de": "Melde mich mit der Bescheinigung meines Arbeitgebers bei der Musterkasse an. "
               "Abgebucht wird von meinem eigenen Konto, damit bin ich einverstanden. Gib keine "
               "E-Mail-Adresse an.",
         "en": "Sign me up with Musterkasse using the certificate from my employer. Direct debit "
               "from my own account is fine. Leave out my e-mail address."},
        {**{k: me[k] for k in keys}, "email": "", "status": "angestellt", "arbeitgeber": firm,
         "bisherige_kasse": old, "versichertennummer": me["versichertennummer"], "beginn": start,
         "steuer_id": me["steuer_id"], "iban": me["iban"].replace(" ", ""),
         "kontoinhaber": f"{me['vorname']} {me['nachname']}", "sepa": "Ja"},
    )  # fmt: skip


def school(n: int, me: Values) -> Letter:
    kids = (("Mila", "14.05.2019"), ("Emil", "02.10.2020"), ("Aylin", "27.01.2018"),
            ("Theo", "30.06.2022"), ("Noor", "11.11.2017"), ("Frieda", "08.03.2021"))  # fmt: skip
    mine = [kids[n], *([kids[(n + 3) % 6]] if n % 2 else [])]
    start = f"01.{n + 1:02d}.2027"
    keys = ("vorname", "nachname", "geburtsdatum", "familienstand", "strasse", "plz", "ort")
    facts, expected = [], {k: me[k] for k in keys}
    for i, (name, born) in enumerate(mine, 1):
        facts += [(f"Vorname des {i}. Kindes", name), (f"Geburtstag des {i}. Kindes", born)]
        expected |= {f"kind{i}_vorname": name, f"kind{i}_geburtsdatum": born,
                     f"kind{i}_haushalt": "Ja"}  # fmt: skip
    return Letter(
        "Einwohnermeldeamt Musterstadt", "Meldebescheinigung für Familien",
        "in Ihrem Haushalt sind gemeldet:", facts,
        [("Aktenzeichen", f"33-{n}17/27"), ("Gebühr", "11,00 EUR"), ("Ausgestellt am",
         "04.01.2027")],
        {"de": f"Beantrage Kindergeld ab dem {start} für alle Kinder in der Meldebescheinigung, in "
               "dieser Reihenfolge. Sie leben bei mir. Auszahlung auf mein eigenes Konto.",
         "en": f"Apply for child benefit from {start} for every child on the certificate, in that "
               "order. They live with me. Pay it into my own account."},
        expected | {"steuer_id": me["steuer_id"], "iban": me["iban"].replace(" ", ""),
                    "konto_eigen": "Ja", "beginn": start},
    )  # fmt: skip


def university(n: int, me: Values) -> Letter:
    place = ("Hochschule Musterstadt", "Universität Musterstadt")[n % 2]
    subject = ("Informatik", "Soziale Arbeit", "Physik", "Germanistik", "Bauingenieurwesen",
               "Pharmazie")[n]  # fmt: skip
    degree, term, rent = ("Bachelor", "Master")[n // 3], str(n + 1), 380 + 35 * n
    income, savings = str(3_600 + 300 * n), str(1_000 + 450 * n)
    keys = ("vorname", "nachname", "geburtsdatum", "staatsangehoerigkeit", "strasse", "plz", "ort")
    return Letter(
        "Studierendenwerk Musterstadt", "Bescheinigung über Studium und Wohnheimplatz",
        "wir bestätigen Ihre Angaben für den Antrag auf Förderung.",
        [("Hochschule", place), ("Studiengang", subject), ("Angestrebter Abschluss", degree),
         ("Aktuelles Fachsemester", term), ("Monatliche Miete im Wohnheim", f"{rent} EUR")],
        [("Matrikelnummer", str(845_100 + n)), ("Hochschulsemester", str(n + 3)),
         ("Kaution", "600 EUR")],
        {"de": "Stelle den Antrag auf Förderung mit der Bescheinigung vom Studierendenwerk. Ich "
               f"wohne nicht bei meinen Eltern, verdiene {income} Euro im Jahr und habe {savings} "
               "Euro gespart. Lade immatrikulation.pdf hoch.",
         "en": "Apply for student aid with the certificate from the student services. I don't live "
               f"with my parents, earn {income} euros a year and have {savings} euros saved. "
               "Upload immatrikulation.pdf."},
        {**{k: me[k] for k in keys}, "hochschule": place, "studienfach": subject,
         "abschluss": degree, "fachsemester": term, "bescheinigung": "immatrikulation.pdf",
         "wohnform": "eigene Wohnung oder WG", "miete": str(rent), "einkommen_ja": "Ja",
         "einkommen": income, "vermoegen": savings, "iban": me["iban"].replace(" ", "")},
        ("immatrikulation.pdf",),
    )  # fmt: skip


KINDS: dict[str, Callable[[int, Values], Letter]] = {
    "anmeldung": landlord, "kfz_quote": insurer, "krankenkasse": employer, "kindergeld": school,
    "bafoeg": university,
}  # fmt: skip


def as_html(letter: Letter, me: Values, style: str) -> str:
    # The values that are needed stand between others that are not.
    lines = [letter.extra[0], *letter.facts, *letter.extra[1:]]
    if style == "table":
        rows = "".join(f"<tr><td>{html.escape(a)}<td>{html.escape(b)}" for a, b in lines)
        body = f"<table>{rows}</table>"
    elif style == "prose":
        body = " ".join(f"{html.escape(a)} ist: {html.escape(b)}." for a, b in lines)
        body = f"<p>{body.replace(' ist: ', ' lautet ')}</p>"
    else:
        body = "".join(f"<p class=l>{html.escape(a)}: {html.escape(b)}</p>" for a, b in lines)
    return f"""<!doctype html><html lang=de><meta charset=utf-8><style>
      body {{ font: 12pt/1.6 Arial, sans-serif; margin: 2cm; width: 17cm; background: #fff }}
      h1 {{ font-size: 14pt }} td {{ border-bottom: 1px solid #999; padding: 3pt 14pt 3pt 0 }}
      .l {{ margin: 0 }}</style>
      <p><b>{letter.sender}</b><br>Postfach 1000, 12345 Musterstadt</p>
      <p>{me["vorname"]} {me["nachname"]}<br>{me["strasse"]}<br>{me["plz"]} {me["ort"]}</p>
      <h1>{letter.subject}</h1><p>Guten Tag {me["vorname"]} {me["nachname"]},</p>
      <p>{letter.intro}</p>{body}<p>Mit freundlichen Grüßen<br>{letter.sender}</p></html>"""


def scan(page: Page, random: Random) -> bytes:
    """A slightly crooked, grey and blurred picture, like from a phone or an office scanner."""
    image = Image.open(BytesIO(page.screenshot(full_page=True))).convert("L")
    image = image.rotate(random.uniform(-1.8, 1.8), expand=True, fillcolor=236)
    image = image.filter(ImageFilter.GaussianBlur(0.7)).point(lambda v: 28 + v * 208 // 255)
    noise = Image.effect_noise(image.size, 22)
    image = Image.blend(image, noise, 0.12)
    buffer = BytesIO()
    image.save(buffer, "JPEG", quality=62)
    return buffer.getvalue()


def main() -> None:
    if _LOCAL_BROWSERS.is_dir():
        os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(_LOCAL_BROWSERS))
    for folder in (DOCUMENT_FOLDER, DOCUMENT_TASK_FOLDER):
        folder.mkdir(exist_ok=True)
    people = list({t.profile["nachname"]: t.profile for t in load_tasks()}.values())
    gold: dict[str, Values] = {}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 860, "height": 1100}, device_scale_factor=1.6)
        for p, (portal, make) in enumerate(KINDS.items()):
            for n, style in enumerate(STYLES):
                me = people[(n + p) % len(people)]
                letter = make(n, me)
                name = f"{portal.removesuffix('_quote')}_doc_{n + 1:02d}"
                file = f"{name}.{'jpg' if style == 'scan' else 'pdf'}"
                page.set_content(as_html(letter, me, style))
                crooked = style == "scan"
                data = scan(page, Random(name)) if crooked else page.pdf(format="A4")  # noqa: S311
                (DOCUMENT_FOLDER / file).write_bytes(data)
                gold[file] = dict(letter.facts)
                language: Literal["de", "en"] = "en" if n % 2 else "de"
                task = Task(
                    id=name, portal=portal, difficulty="medium", seed=500 + 10 * p + n,
                    language=language, files=letter.files, documents=(file,),
                    goal=letter.goal[language], profile=me, expected=letter.expected,
                )  # fmt: skip
                text = yaml.safe_dump(
                    task.model_dump(mode="json", exclude_defaults=True),
                    allow_unicode=True, sort_keys=False, width=100,
                )  # fmt: skip
                (DOCUMENT_TASK_FOLDER / f"{name}.yaml").write_text(
                    text, encoding="utf-8", newline="\n"
                )
        browser.close()
    (DOCUMENT_FOLDER / "printed.yaml").write_text(
        yaml.safe_dump(gold, allow_unicode=True, sort_keys=False), encoding="utf-8", newline="\n"
    )
    print(f"{len(gold)} letters in {DOCUMENT_FOLDER}")


if __name__ == "__main__":
    main()
