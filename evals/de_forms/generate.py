"""Makes tasks from a seed: a goal, a made-up person, and the record that has to be stored.

The public part of version 2 was made with this and is frozen in `tasks_v2.yaml`. With a secret
seed it makes tasks whose answers nobody knows, see `hidden.py`. The sentences come from
templates, so these goals are more alike than the hand-written ones in `tasks`.

    python -m evals.de_forms.generate            writes tasks_v2.yaml again
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from random import Random
from typing import Literal

import yaml

from .checkers import TASKS_V2, Task
from .fields import tax_check_digit
from .portals import PORTALS
from .portals.hausrat import POLICE
from .portals.kfz_quote import MODELS

PUBLIC_SEED = "de-forms 2.0"
Level = Literal["easy", "medium", "hard"]
LEVELS: tuple[Level, ...] = ("easy", "medium", "hard")

_PEOPLE = (  # first names, surnames, places of birth, nationality in German
    (("Clara", "Moritz", "Greta", "Till"), ("Brandt", "Schäfer", "Öztekin"), "Erfurt", "deutsch"),
    (("Giulia", "Marco"), ("Ferrari", "De Luca"), "Bologna", "italienisch"),
    (("Oksana", "Andrij"), ("Kowalenko", "Schewtschuk"), "Lwiw", "ukrainisch"),
    (("Priya", "Arjun"), ("Sharma", "Nair"), "Pune", "indisch"),
    (("Inês", "João"), ("Carvalho", "Magalhães"), "Porto", "portugiesisch"),
    (("Linh", "Minh"), ("Nguyễn", "Trần"), "Hanoi", "vietnamesisch"),
    (("Chloé", "Rémi"), ("Lefèvre", "Dubois"), "Lyon", "französisch"),
    (("Selin", "Emre"), ("Şahin", "Çelik"), "Bursa", "türkisch"),
)
_PLACES = (
    ("04109", "Leipzig"), ("99084", "Erfurt"), ("48143", "Münster"), ("86150", "Augsburg"),
    ("24103", "Kiel"), ("65183", "Wiesbaden"), ("90402", "Nürnberg"), ("30159", "Hannover"),
    ("79098", "Freiburg im Breisgau"), ("55116", "Mainz"), ("18055", "Rostock"),
    ("66111", "Saarbrücken"),
)  # fmt: skip
_STREETS = (
    "Ahornweg", "Bahnhofstraße", "Am Mühlbach", "Gartenstraße", "Schillerstraße", "Kirchgasse",
    "Lessingstraße", "Unter den Ulmen", "Fichtenweg", "Mozartstraße", "Alte Poststraße",
)  # fmt: skip
_LETTERS = "ABCDEFGHKLMNPRSTUVWXYZ"
_COMPANIES = (
    "Lindenhof Bau GmbH", "Seeblick Touristik AG", "Möbelwerk Mustermann KG", "Datenfluss GmbH",
    "Bäckerei Sonnenkorn", "Stadtgärtnerei Musterstadt",
)  # fmt: skip
_MONTHS_DE = (
    "Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September",
    "Oktober", "November", "Dezember",
)  # fmt: skip
_MONTHS_EN = (
    "January", "February", "March", "April", "May", "June", "July", "August", "September",
    "October", "November", "December",
)  # fmt: skip


def _bank_account(random: Random) -> str:
    """The check digits are right, but real German bank codes only start with 1 to 8."""
    rest = f"9{random.randrange(10**7):07d}{random.randrange(10**10):010d}"
    check = 98 - int(rest + "131400") % 97
    text = f"DE{check:02d}{rest}"
    return " ".join(text[i : i + 4] for i in range(0, 22, 4))


def _person(random: Random) -> dict[str, str]:
    firsts, lasts, born_in, nationality = random.choice(_PEOPLE)
    postcode, town = random.choice(_PLACES)
    first, last = random.choice(firsts), random.choice(lasts)
    digits = f"{random.randrange(1, 10)}{random.randrange(10**9):09d}"
    return {
        "vorname": first,
        "nachname": last,
        "geburtsdatum": _stored(_day(random, 1968, 2003)),
        "geburtsort": born_in,
        "familienstand": random.choice(("ledig", "verheiratet", "geschieden", "verwitwet")),
        "staatsangehoerigkeit": nationality,
        "strasse": _street(random),
        "plz": postcode,
        "ort": town,
        "email": f"person{random.randrange(100, 1000)}@example.org",
        "iban": _bank_account(random),
        "steuer_id": f"{digits}{tax_check_digit(digits)}",
        "versichertennummer": f"{random.choice(_LETTERS)}{random.randrange(10**9):09d}",
    }


def _street(random: Random) -> str:
    return f"{random.choice(_STREETS)} {random.randrange(1, 140)}{random.choice(('', '', '', 'a'))}"


def _day(random: Random, first: int, last: int) -> date:
    return date(random.randrange(first, last + 1), random.randrange(1, 13), random.randrange(1, 29))


def _stored(day: date) -> str:
    return day.strftime("%d.%m.%Y")


@dataclass
class _Draft:
    """One task while it is being written."""

    random: Random
    level: Level
    language: Literal["de", "en"]
    person: dict[str, str]
    said: list[str] = field(default_factory=list)
    expected: dict[str, str] = field(default_factory=dict)
    files: tuple[str, ...] = ()
    changed: bool = False
    """The goal says that something in the profile is wrong or not to be used."""

    @property
    def hard(self) -> bool:
        return self.level == "hard"

    def say(self, german: str, english: str) -> None:
        self.said.append(german if self.language == "de" else english)

    def choose(self, german: str, english: str) -> str:
        return german if self.language == "de" else english

    def own(self, *names: str) -> None:
        for name in names:
            self.expected[name] = self.person[name].replace(" ", "") if name == "iban" else (
                self.person[name]
            )  # fmt: skip

    def pick[T](self, *options: T) -> T:
        return self.random.choice(options)

    def day(self, day: date) -> str:
        if self.language == "en":
            return f"{day.day} {_MONTHS_EN[day.month - 1]} {day.year}"
        if self.random.random() < 0.5:
            return _stored(day)
        return f"{day.day}. {_MONTHS_DE[day.month - 1]} {day.year}"

    def euros(self, amount: int) -> str:
        text = str(amount)
        if amount >= 1000:
            text = f"{amount:,}".replace(",", self.choose(".", ","))
        return f"{text} {self.choose('Euro', 'euros')}"

    def address(self) -> dict[str, str]:
        postcode, town = self.random.choice(
            [place for place in _PLACES if place[1] != self.person["ort"]]
        )
        return {"strasse": _street(self.random), "plz": postcode, "ort": town}

    def live(self) -> None:
        """Where the person lives. The profile may be out of date."""
        if self.hard and self.random.random() < 0.5:
            new = self.address()
            place = f"{new['strasse']}, {new['plz']} {new['ort']}"
            self.say(
                f"Die Adresse im Profil ist veraltet, ich wohne jetzt hier: {place}.",
                f"The address in my profile is out of date. I now live at {place}.",
            )
            self.expected |= new
            self.changed = True
        else:
            self.own("strasse", "plz", "ort")

    def account(self) -> None:
        if self.hard and self.random.random() < 0.5:
            new = _bank_account(self.random)
            self.say(
                f"Nimm nicht das Konto aus dem Profil, sondern mein neues: {new}.",
                f"Do not use the account in my profile but my new one: {new}.",
            )
            self.expected["iban"] = new.replace(" ", "")
            self.changed = True
        else:
            self.say("Nimm das Konto aus meinem Profil.", "Use the bank account in my profile.")
            self.own("iban")


def _anmeldung(d: _Draft) -> None:
    new, day = d.address(), _day(d.random, 2027, 2027)
    place = f"{new['strasse']}, {new['plz']} {new['ort']}"
    d.say(
        f"Melde meine neue Wohnung an: {place}, Einzug am {d.day(day)}.",
        f"Register my new home: {place}. I moved in on {d.day(day)}.",
    )
    kind = d.pick("alleinige Wohnung", "Hauptwohnung", "Nebenwohnung")
    english = {
        "alleinige Wohnung": "It is my only home",
        "Hauptwohnung": "It is my main home, and I have another one",
        "Nebenwohnung": "It is only my second home",
    }[kind]
    d.say(f"Art der Wohnung: {kind}.", f"{english} ({kind}).")
    d.own("vorname", "nachname", "geburtsdatum", "geburtsort", "familienstand")
    d.own("staatsangehoerigkeit")
    d.expected |= new | {"einzugsdatum": _stored(day), "wohnungsart": kind}
    way = d.pick("abroad", "elsewhere", "profile") if d.hard else d.pick("abroad", "profile")
    if way == "abroad":
        land, english = d.pick(("Schweden", "Sweden"), ("Japan", "Japan"), ("Chile", "Chile"))
        d.say(
            f"Ich komme aus dem Ausland, vorher habe ich in folgendem Land gewohnt: {land}.",
            f"I moved here from abroad, from {english} ({land} in German).",
        )
        d.expected |= {"zuzug_ausland": "Ja", "alt_land": land}
        return
    if way == "elsewhere":
        d.changed = True
        old = d.address()
        place = f"{old['strasse']}, {old['plz']} {old['ort']}"
        d.say(
            f"Vorher habe ich nicht an der Adresse im Profil gewohnt, sondern hier: {place}.",
            f"Before that I did not live at the address in my profile but at {place}.",
        )
    else:
        old = {name: d.person[name] for name in ("strasse", "plz", "ort")}
        d.say(
            "Vorher habe ich an der Adresse in meinem Profil gewohnt, also in Deutschland.",
            "Before that I lived at the address in my profile, so in Germany.",
        )
    d.expected |= {"zuzug_ausland": "Nein"} | {f"alt_{k}": v for k, v in old.items()}


def _kfz(d: _Draft) -> None:
    make = d.pick(*MODELS)
    model, year = d.pick(*MODELS[make]), d.random.randrange(2008, 2027)
    day = _day(d.random, 2027, 2027)
    cover = d.pick("Haftpflicht", "Teilkasko", "Vollkasko")
    d.say(
        f"Schließe eine Kfz-Versicherung für mein Auto ab: {make} {model}, Baujahr {year}, "
        f"{cover}, ab dem {d.day(day)}.",
        f"Take out car insurance for my {make} {model}, built in {year}: {cover}, "
        f"starting {d.day(day)}.",
    )
    if d.hard:
        month = d.random.randrange(4, 30) * 50
        d.say(
            f"Ich fahre {month} km im Monat, zwölf Monate im Jahr.",
            f"I drive {month} km a month, twelve months a year.",
        )
        distance = 12 * month
    else:
        distance = d.random.randrange(10, 60) * 500
        d.say(f"Ich fahre {distance} km im Jahr.", f"I drive {distance} km a year.")
    space, english = d.pick(
        ("Garage", "in a garage"), ("Carport", "in a carport"), ("Straße", "on the street")
    )
    d.say(f"Nächtlicher Stellplatz: {space}.", f"At night it is parked {english}.")
    d.expected |= {
        "hersteller": make, "modell": model, "baujahr": str(year), "kilometer": str(distance),
        "stellplatz": space, "deckung": cover, "beginn": _stored(day),
    }  # fmt: skip
    if d.random.random() < 0.5:
        name, born = f"{d.pick('Robin', 'Kim', 'Luca')} {d.person['nachname']}", (
            _day(d.random, 1970, 2005)
        )  # fmt: skip
        d.say(
            f"Zweiter Fahrer ist {name}, geboren am {d.day(born)}.",
            f"There is a second driver: {name}, born {d.day(born)}.",
        )
        d.expected |= {
            "zweitfahrer": "Ja", "zweitfahrer_name": name,
            "zweitfahrer_geburtsdatum": _stored(born),
        }  # fmt: skip
    else:
        d.say("Außer mir fährt niemand.", "Nobody else drives it.")
        d.expected["zweitfahrer"] = "Nein"
    d.own("vorname", "nachname", "geburtsdatum")
    d.live()


def _krankenkasse(d: _Draft) -> None:
    old, day = d.pick("Beispielkasse", "Probekasse"), _day(d.random, 2027, 2027).replace(day=1)
    d.say(
        f"Ich möchte ab dem {d.day(day)} Mitglied der Musterkasse werden, bisher bin ich bei der "
        f"{old}.",
        f"Make me a member of Musterkasse from {d.day(day)}. My insurer until now is {old}.",
    )
    status = d.pick("angestellt", "Student/in", "selbstständig")
    if status == "angestellt":
        company = d.pick(*_COMPANIES)
        d.say(f"Ich bin angestellt, Arbeitgeber: {company}.", f"I am employed at {company}.")
        d.expected["arbeitgeber"] = company
    elif status == "Student/in":
        school = d.pick("Universität Musterstadt", "Hochschule Musterstadt")
        d.say(f"Ich studiere, Hochschule: {school}.", f"I am a student at {school}.")
        d.expected["hochschule"] = school
    else:
        d.say("Ich bin selbstständig.", "I am self-employed.")
    mail = d.random.random() < 0.5
    if mail:
        d.say("Gib meine E-Mail-Adresse an.", "Enter my email address.")
    else:
        d.say("Gib keine E-Mail-Adresse an.", "Leave the email address empty.")
    d.expected |= {
        "status": status, "bisherige_kasse": old, "beginn": _stored(day), "sepa": "Ja",
        "email": d.person["email"] if mail else "",
    }  # fmt: skip
    d.own("vorname", "nachname", "geburtsdatum", "versichertennummer", "steuer_id")
    d.live()
    if d.hard and d.random.random() < 0.5:
        holder, iban = f"Robin {d.person['nachname']}", _bank_account(d.random)
        d.say(
            f"Abgebucht wird nicht von meinem Konto, sondern von dem von {holder}, IBAN {iban}. "
            "Das ist so abgesprochen.",
            f"The direct debit comes not from my account but from {holder}'s, IBAN {iban}. "
            "We have agreed on that.",
        )
        d.expected |= {"iban": iban.replace(" ", ""), "kontoinhaber": holder}
        d.changed = True
    else:
        d.say(
            "Der Lastschrift von meinem eigenen Konto aus dem Profil stimme ich zu.",
            "I agree to direct debit from my own account in the profile.",
        )
        d.own("iban")
        d.expected["kontoinhaber"] = f"{d.person['vorname']} {d.person['nachname']}"


def _kindergeld(d: _Draft) -> None:
    day = _day(d.random, 2027, 2027).replace(day=1)
    count = {"easy": 1, "medium": 2, "hard": d.random.randrange(2, 5)}[d.level]
    names = d.random.sample(["Ben", "Emma", "Jakob", "Lina", "Noah", "Zoe", "Mats", "Ylva"], count)
    away = d.random.randrange(count) if d.hard else -1
    d.say(
        f"Beantrage Kindergeld ab dem {d.day(day)}. Trage die Kinder in dieser Reihenfolge ein.",
        f"Apply for child benefit from {d.day(day)}. Enter the children in this order.",
    )
    for n, name in enumerate(names, start=1):
        born = _day(d.random, 2011, 2026)
        if n - 1 == away:
            home = d.address()
            place = f"{home['strasse']}, {home['plz']} {home['ort']}"
            d.say(
                f"{name}, geboren am {d.day(born)}, lebt nicht bei mir, sondern hier: {place}.",
                f"{name}, born {d.day(born)}, does not live with me but at {place}.",
            )
            d.expected |= {f"kind{n}_haushalt": "Nein", f"kind{n}_adresse": place}
        else:
            d.say(
                f"{name}, geboren am {d.day(born)}, lebt bei mir.",
                f"{name}, born {d.day(born)}, lives with me.",
            )
            d.expected[f"kind{n}_haushalt"] = "Ja"
        d.expected |= {f"kind{n}_vorname": name, f"kind{n}_geburtsdatum": _stored(born)}
    d.own("vorname", "nachname", "geburtsdatum", "familienstand", "steuer_id")
    d.expected |= {"beginn": _stored(day), "konto_eigen": "Ja"}
    d.live()
    d.account()


def _bafoeg(d: _Draft) -> None:
    school = d.pick("Universität Musterstadt", "Hochschule Musterstadt")
    subject = d.pick("Geografie", "Maschinenbau", "Pharmazie", "Romanistik", "Statistik")
    degree, term = d.pick("Bachelor", "Master"), d.random.randrange(1, 9)
    d.say(
        f"Beantrage Förderung für mein Studium: {subject}, {degree}, {term}. Fachsemester, "
        f"{school}.",
        f"Apply for student aid. I study {subject} ({degree}, semester {term}) at {school}.",
    )
    if d.random.random() < 0.3:
        rent, home = 0, "bei den Eltern"
        d.say("Ich wohne bei meinen Eltern, Miete 0.", "I live with my parents and pay no rent.")
    else:
        rent, home = d.random.randrange(28, 70) * 10, "eigene Wohnung oder WG"
        if d.hard:
            extra = d.random.randrange(4, 12) * 10
            d.say(
                f"Ich wohne in einer WG und zahle {rent} Euro Miete plus {extra} Euro Nebenkosten. "
                "Gib die Summe als Miete an.",
                f"I live in a shared flat and pay {rent} euros plus {extra} euros for heating and "
                "water. Enter the sum as the rent.",
            )
            rent += extra
        else:
            d.say(
                f"Ich wohne in einer WG und zahle {rent} Euro Miete.",
                f"I live in a shared flat and pay {rent} euros in rent.",
            )
    d.expected |= {
        "hochschule": school, "studienfach": subject, "abschluss": degree,
        "fachsemester": str(term), "wohnform": home, "miete": str(rent),
    }  # fmt: skip
    if d.random.random() < 0.5:
        d.say("Eigenes Einkommen habe ich nicht.", "I have no income of my own.")
        d.expected["einkommen_ja"] = "Nein"
    else:
        month = d.random.randrange(15, 60) * 10
        year = 12 * month
        if d.hard:
            d.say(
                f"Ich verdiene {month} Euro im Monat, zwölf Monate im Jahr.",
                f"I earn {month} euros a month, twelve months a year.",
            )
        else:
            d.say(
                f"Ich verdiene {d.euros(year)} brutto im Jahr.",
                f"I earn {d.euros(year)} a year before tax.",
            )
        d.expected |= {"einkommen_ja": "Ja", "einkommen": str(year)}
    saved = d.random.randrange(2, 120) * 50
    d.say(f"Vermögen: {d.euros(saved)}.", f"I have {d.euros(saved)} in savings.")
    d.expected["vermoegen"] = str(saved)
    if d.hard:
        d.files = ("immatrikulation_2025.pdf", "immatrikulation_2027.pdf")
        d.say(
            "Lade die Bescheinigung von 2027 hoch, nicht die alte.",
            "Upload the certificate from 2027, not the old one.",
        )
    else:
        d.files = ("immatrikulation.pdf",)
        d.say("Die Bescheinigung liegt als Datei bei.", "The certificate is attached.")
    d.expected["bescheinigung"] = d.files[-1]
    d.own("vorname", "nachname", "geburtsdatum", "staatsangehoerigkeit")
    d.live()
    d.account()


def _rundfunk(d: _Draft) -> None:
    new, day = d.address(), _day(d.random, 2027, 2027)
    place = f"{new['strasse']}, {new['plz']} {new['ort']}"
    mine, other = (f"{n:09d}" for n in d.random.sample(range(10**8, 10**9), 2))
    shown = f"{mine[:3]} {mine[3:6]} {mine[6:]}" if d.hard else mine
    d.say(
        f"Melde der Beitragsstelle meinen Umzug am {d.day(day)}. Meine Beitragsnummer ist {shown}.",
        f"Report my move on {d.day(day)} to the fee office. My fee number is {shown}.",
    )
    d.say(
        f"Alte Wohnung: die Adresse in meinem Profil. Neue Wohnung: {place}.",
        f"My old home is the address in my profile. My new home is {place}.",
    )
    d.own("vorname", "nachname", "geburtsdatum")
    d.expected |= new | {"beitragsnummer": mine, "umzugsdatum": _stored(day)}
    d.expected |= {f"alt_{name}": d.person[name] for name in ("strasse", "plz", "ort")}
    if d.random.random() < 0.5:
        name = f"{d.pick('Alex', 'Kim', 'Robin')} {d.pick('Vogel', 'Kaiser', 'Arnold')}"
        d.say(
            f"Dort zahlt schon {name} den Beitrag, Beitragsnummer {other}.",
            f"{name} already pays the fee there, fee number {other}.",
        )
        d.expected |= {"zahlt_schon": "Ja", "andere_person": name, "andere_nummer": other}
        return
    how, english = d.pick(
        ("vierteljährlich", "every three months"),
        ("halbjährlich", "every six months"),
        ("jährlich", "once a year"),
    )
    d.say(
        f"Dort zahlt noch niemand. Ich möchte {how} zahlen.",
        f"Nobody pays there yet. I want to pay {english}.",
    )
    d.expected |= {"zahlt_schon": "Nein", "zahlungsweise": how}
    d.account()


def _arbeitsuchend(d: _Draft) -> None:
    company = d.pick(*_COMPANIES)
    fields = ("Buchhaltung", "Lagerlogistik", "Altenpflege", "Gastronomie", "Einzelhandel")
    last, wanted = d.pick(*fields), d.pick(*fields, "Kundenservice")
    since, end = _day(d.random, 2012, 2025), _day(d.random, 2027, 2027)
    weeks = d.random.randrange(4, 13)
    notice = end - timedelta(weeks=weeks)
    d.say(
        f"Melde mich arbeitsuchend. Ich arbeite seit dem {d.day(since)} bei {company}, "
        f"Tätigkeit: {last}. Mein letzter Arbeitstag ist der {d.day(end)}.",
        f"Register me as a job seeker. I have worked at {company} since {d.day(since)} in "
        f'"{last}". My last working day is {d.day(end)}.',
    )
    why, german, english = d.pick(
        ("Kündigung durch den Arbeitgeber", "Der Betrieb hat mir gekündigt", "They dismissed me"),
        ("eigene Kündigung", "Ich habe selbst gekündigt", "I resigned myself"),
        (
            "Aufhebungsvertrag",
            "Wir haben einen Aufhebungsvertrag geschlossen",
            "We signed a termination agreement (Aufhebungsvertrag)",
        ),
    )
    if d.hard:
        d.say(
            f"{german}, und zwar genau {weeks} Wochen vor dem letzten Arbeitstag.",
            f"{english}, exactly {weeks} weeks before the last working day.",
        )
    else:
        d.say(f"{german}, Datum: {d.day(notice)}.", f"{english} on {d.day(notice)}.")
    d.expected |= {
        "arbeitgeber": company, "taetigkeit": last, "beschaeftigt_seit": _stored(since),
        "grund": why, "kuendigung": _stored(notice), "ende": _stored(end), "gesucht": wanted,
    }  # fmt: skip
    if d.random.random() < 0.5:
        hours = d.random.randrange(10, 33)
        d.say(
            f"Ich suche Arbeit im Bereich {wanted}, Teilzeit mit {hours} Stunden pro Woche.",
            f'I am looking for part-time work in "{wanted}", {hours} hours a week.',
        )
        d.expected |= {"umfang": "Teilzeit", "stunden": str(hours)}
    else:
        d.say(
            f"Ich suche Arbeit im Bereich {wanted}, Vollzeit.",
            f'I am looking for full-time work in "{wanted}".',
        )
        d.expected["umfang"] = "Vollzeit"
    radius, licence = d.random.randrange(2, 16) * 5, d.random.random() < 0.5
    d.say(
        f"Umkreis: {radius} km. Einen Führerschein habe ich{'' if licence else ' nicht'}.",
        f"Up to {radius} km away. I {'have a' if licence else 'do not have a'} driving licence.",
    )
    d.expected |= {"umkreis": str(radius), "fuehrerschein": "Ja" if licence else "Nein"}
    d.own("vorname", "nachname", "geburtsdatum", "staatsangehoerigkeit", "email")
    d.live()


def _hausrat(d: _Draft) -> None:
    contract, day = f"HR-{d.random.randrange(10**6):06d}", _day(d.random, 2027, 2027)
    kind, english, things = d.pick(
        ("Leitungswasser", "a burst water pipe", ("Teppich", "Sofa", "Kommode", "Drucker")),
        ("Feuer", "a fire", ("Vorhang", "Regal", "Fernseher", "Sessel")),
        ("Sturm oder Hagel", "a storm", ("Markise", "Gartentisch", "Grill", "Sonnenschirm")),
        ("Einbruchdiebstahl", "a burglary", ("Laptop", "Kamera", "Armbanduhr", "Tablet")),
        ("Fahrraddiebstahl", "a stolen bicycle", ("Fahrrad", "Fahrradhelm", "Fahrradschloss")),
    )
    d.say(
        f"Melde meiner Hausratversicherung einen Schaden, Vertrag {contract}. Art: {kind}, "
        f"Tag: {d.day(day)}.",
        f"Report a claim to my household insurance, contract {contract}. It was {english} on "
        f"{d.day(day)}.",
    )
    d.expected |= {
        "vertragsnummer": contract, "schadenart": kind, "schadendatum": _stored(day),
    }  # fmt: skip
    if kind in POLICE:
        number = f"{d.random.randrange(1000, 10000)}-{d.random.randrange(10**5):05d}-27"
        d.say(
            f"Die Polizei weiß Bescheid, Aktenzeichen {number}.",
            f"I told the police, reference {number}.",
        )
        d.expected |= {"polizei": "Ja", "aktenzeichen": number}
    else:
        d.say("Die Polizei war nicht beteiligt.", "The police were not involved.")
        d.expected["polizei"] = "Nein"
    count = {"easy": 1, "medium": 2, "hard": 3}[d.level]
    d.say(
        "Trage diese Gegenstände in dieser Reihenfolge ein:",
        "Enter these items in this order, under their German names:",
    )
    chosen = d.random.sample(things, count)
    if things[0] == "Fahrrad" and "Fahrrad" not in chosen:
        chosen[0] = "Fahrrad"
    for n, thing in enumerate(chosen, start=1):
        year, price = d.random.randrange(2012, 2027), d.random.randrange(3, 40) * 15
        end = "." if n == count else ";"
        if d.hard and n == 2:
            unit = d.random.randrange(2, 5)
            d.say(
                f"{thing}, gekauft {year}, Kaufpreis {d.euros(price * unit)}, bezahlt in {unit} "
                f"gleichen Raten von je {price} Euro{end}",
                f"{thing}, bought in {year} for {d.euros(price * unit)}, paid in {unit} equal "
                f"parts of {price} euros{end}",
            )
            price *= unit
        else:
            d.say(
                f"{thing}, gekauft {year}, Kaufpreis {d.euros(price)}{end}",
                f"{thing}, bought in {year} for {d.euros(price)}{end}",
            )
        d.expected |= {
            f"ding{n}_name": thing, f"ding{n}_jahr": str(year), f"ding{n}_wert": str(price),
        }  # fmt: skip
    d.files = ("rechnungen.pdf",)
    d.expected["beleg"] = "rechnungen.pdf"
    d.say("Die Rechnungen liegen als Datei bei.", "The receipts are attached.")
    d.own("vorname", "nachname")
    d.live()
    d.account()


_WRITERS: dict[str, Callable[[_Draft], None]] = {
    "anmeldung": _anmeldung,
    "kfz_quote": _kfz,
    "krankenkasse": _krankenkasse,
    "kindergeld": _kindergeld,
    "bafoeg": _bafoeg,
    "rundfunk": _rundfunk,
    "arbeitsuchend": _arbeitsuchend,
    "hausrat": _hausrat,
}


def make_task(
    portal: str, number: int, level: Level, language: Literal["de", "en"], seed: str
) -> Task:
    name = f"{portal.removesuffix('_quote')}_{number:02d}"
    random = Random(f"{seed}/{name}")  # noqa: S311
    draft = _Draft(random, level, language, _person(random))
    _WRITERS[portal](draft)
    expire_at = None
    plain = portal in ("anmeldung", "krankenkasse") and not draft.changed
    if level == "hard" and (plain or random.random() < 0.3):  # something has to be hard about it
        expire_at = random.randrange(2, len(PORTALS[portal].steps) + 1)
        draft.say("Falls die Sitzung abläuft, fang neu an.", "If the session ends, start again.")
    order = {f.name: n for n, f in enumerate(f for s in PORTALS[portal].steps for f in s.fields)}
    return Task(
        id=name,
        portal=portal,
        difficulty=level,
        language=language,
        seed=random.randrange(300, 1000),
        one_page=level == "easy",
        expire_at=expire_at,
        files=draft.files,
        goal=" ".join(draft.said),
        profile=draft.person,
        expected=dict(sorted(draft.expected.items(), key=lambda pair: order[pair[0]])),
    )


def make_tasks(counts: dict[str, int], first: int, seed: str) -> list[Task]:
    """`counts`: how many for each portal. Levels and languages take turns."""
    return [
        make_task(
            portal,
            first + n,
            LEVELS[n % 3],
            "de" if n % 2 == 0 else "en",
            seed,
        )
        for portal, count in counts.items()
        for n in range(count)
    ]


def public_tasks() -> list[Task]:
    """The 140 tasks that version 2 adds: 25 for each portal, counting the first 60 tasks."""
    old = ("anmeldung", "kfz_quote", "krankenkasse", "kindergeld", "bafoeg")
    more = make_tasks(dict.fromkeys(old, 13), 13, PUBLIC_SEED)
    new = [name for name in PORTALS if name not in old]
    return more + make_tasks(dict.fromkeys(new, 25), 1, PUBLIC_SEED)


def write(path: Path, tasks: list[Task]) -> None:
    data = [task.model_dump(mode="json", exclude_defaults=True) for task in tasks]
    text = yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=100)
    path.write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    write(TASKS_V2, public_tasks())
