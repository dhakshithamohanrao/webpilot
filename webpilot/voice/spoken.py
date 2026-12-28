"""German as it is spoken, turned into what a form expects, and back.

Speech recognition writes "vierzehnter März", "8 0 3 3 1" or "M wie Martha, E wie Emil". A form
wants "14.03.", "80331" and "Me". These are fixed rules, so the same words always give the same
result, and the user sees the result before anything happens.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher

_ONES = ("null", "eins", "zwei", "drei", "vier", "fünf", "sechs", "sieben", "acht", "neun", "zehn",
         "elf", "zwölf", "dreizehn", "vierzehn", "fünfzehn", "sechzehn", "siebzehn", "achtzehn",
         "neunzehn")  # fmt: skip
_TENS = ("zwanzig", "dreißig", "vierzig", "fünfzig", "sechzig", "siebzig", "achtzig", "neunzig")
_MONTHS = ("januar", "februar", "märz", "april", "mai", "juni", "juli", "august", "september",
           "oktober", "november", "dezember")  # fmt: skip
_ALSO = {"jänner": 1, "feber": 2, "juno": 6, "julei": 7}


def _below_hundred() -> dict[str, int]:
    numbers = {word: i for i, word in enumerate(_ONES)}
    for i, ten in enumerate(_TENS, 2):
        numbers[ten] = i * 10
        for one in range(1, 10):
            numbers[f"{'ein' if one == 1 else _ONES[one]}und{ten}"] = i * 10 + one
    return numbers


_NUMBERS = _below_hundred()
_DIGITS = {word: str(i) for i, word in enumerate(_ONES[:10])} | {"zwo": "2", "ein": "1"}
_SHORT_DAYS = {1: "erst", 3: "dritt", 7: "siebt", 8: "acht"}
_DAYS = {
    _SHORT_DAYS.get(n, word + ("st" if n >= 20 else "t")): n
    for word, n in _NUMBERS.items()
    if 1 <= n <= 31
} | {"siebent": 7}
_ORDINAL = "|".join(sorted(map(re.escape, _DAYS), key=len, reverse=True))
_MONTH_NUMBERS = {name: i for i, name in enumerate(_MONTHS, 1)} | _ALSO
_MONTH = "|".join(_MONTH_NUMBERS)

_DATE = re.compile(
    rf"\b(?:(\d{{1,2}})\.?|({_ORDINAL})e[nrms]?)\s+"
    rf"(?:({_MONTH})|(\d{{1,2}})\.|({_ORDINAL})e[nrms]?)"
    r"(?![a-zäöüß])(?:\s+(\d{4}|[a-zäöüß]{6,}))?",
    re.I,
)
_DIGIT = rf"(?:\d|{'|'.join(_DIGITS)})"
_DIGIT_RUN = re.compile(rf"\b{_DIGIT}(?:[\s,.-]+{_DIGIT}){{2,}}\b", re.I)
# Speech models write the letter itself as "KW", "in" or "er", but know the word after it.
_SPELL = (
    r"(?:[Dd]oppel[- ]?)?(?:[A-Za-zÄÖÜäöüß]{1,2}\.?\s+wie|[A-ZÄÖÜ]\.?\s?W\.?)\s+[A-ZÄÖÜ][a-zäöüß]*"
)
_SPELLED = re.compile(rf"(?:\b([A-Za-zÄÖÜäöüß]+)[,.:]?\s+)?\b({_SPELL}(?:[\s,.]+{_SPELL})+)")
_ONE_LETTER = re.compile(r"(doppel)?[- ]?\b([a-zäöüß])[a-zäöüß]?\.?\s*(?:wie|w\.?)\s+(\w+)", re.I)
_ALPHABET = frozenset(
    """
    anton ärger berta cäsar dora emil friedrich gustav heinrich ida julius kaufmann ludwig
    martha nordpol otto ökonom paula richard samuel siegfried theodor ulrich übermut viktor
    wilhelm xanthippe ypsilon zacharias aachen berlin chemnitz düsseldorf essen frankfurt
    goslar hamburg ingelheim jena köln leipzig münchen nürnberg offenbach potsdam quickborn
    rostock salzwedel tübingen unna völklingen wuppertal xanten zwickau
    """.split()  # noqa: SIM905
)
_THOUSANDS = re.compile(r"(?<![\d.])\d{1,3}(?:\.\d{3})+(?!\.?\d)")
_SPLIT_NUMBER = re.compile(r"\b(\d{2,3})\s(\d{2,3})(?=\s+[A-ZÄÖÜ][a-zäöüß])")


def number(word: str) -> int | None:
    """Up to 9999, the way years are said: "neunzehnhundertsechsundneunzig"."""
    word = word.lower()
    for unit, factor in (("tausend", 1000), ("hundert", 100)):
        if unit in word:
            before, after = word.split(unit, 1)
            much = 1 if before in {"", "ein"} else _NUMBERS.get(before)
            rest = number(after.removeprefix("und")) if after else 0
            if much is None or rest is None or rest >= factor:
                return None
            return much * factor + rest
    return _NUMBERS.get(word)


def tidy(text: str) -> str:
    text = " ".join(text.split())
    text = _SPELLED.sub(_join_letters, text)
    text = _DATE.sub(_date, text)
    text = _THOUSANDS.sub(lambda match: match[0].replace(".", ""), text)
    text = _DIGIT_RUN.sub(_join_digits, text)
    return _SPLIT_NUMBER.sub(_join_postcode, text)


def _date(match: re.Match[str]) -> str:
    day_number, day_word, month_name, month_number, month_word, year_text = match.groups()
    day = int(day_number) if day_number else _DAYS[day_word.lower()]
    if month_name:
        month = _MONTH_NUMBERS[month_name.lower()]
    else:
        month = int(month_number) if month_number else _DAYS[month_word.lower()]
    if not (1 <= day <= 31 and 1 <= month <= 12):
        return match[0]
    date = f"{day:02d}.{month:02d}."
    if not year_text:
        return date
    year = int(year_text) if year_text.isdigit() else number(year_text)
    if year is None or not 1900 <= year <= 2100:
        return f"{date} {year_text}"  # just the next word
    return f"{date}{year}"


def _join_digits(match: re.Match[str]) -> str:
    return "".join(_DIGITS.get(d.lower(), d) for d in re.findall(r"\w+", match[0]))


def _join_postcode(match: re.Match[str]) -> str:
    """ "80 331 München" is one postcode."""
    joined = match[1] + match[2]
    return joined if len(joined) == 5 else match[0]


def _join_letters(match: re.Match[str]) -> str:
    before, spelled = match.groups()
    letters = ""
    for double, letter, word in _ONE_LETTER.findall(spelled):
        letter = word[0] if word.lower() in _ALPHABET else letter
        letters += letter * (2 if double else 1)
    name = letters[0].upper() + letters[1:].lower()
    if before is None:
        return name
    same = SequenceMatcher(None, before.lower(), name.lower()).ratio() >= 0.6
    return name if same else f"{before} {name}"  # "Meier, M wie ..." says the name twice


def is_yes(text: str) -> bool:
    """Only a clear yes and nothing else. "Ja, aber" is no yes."""
    words = re.sub(r"[^\wäöüß ]", " ", text.lower()).split()
    extra = {"ja", "bitte", "genau", "stimmt", "das", "richtig", "ist", "korrekt", "so", "passt"}
    return bool(words) and words[0] in {"ja", "jawohl"} and set(words[1:]) <= extra


def for_speech(text: str) -> str:
    """Long numbers digit by digit, so that a wrong one can be heard."""

    def day(match: re.Match[str]) -> str:
        month = int(match[2])
        if not 1 <= month <= 12:
            return match[0]
        return f"{int(match[1])}. {_MONTHS[month - 1].capitalize()} {match[3]}"

    text = re.sub(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})\b", day, text)

    def spread(match: re.Match[str]) -> str:
        return " ".join(match[0].replace(" ", ""))

    text = re.sub(r"\b[A-Z]{2}\d{2}(?: ?\d{4}){4} ?\d{2}\b", spread, text)
    return re.sub(r"\b[A-Z]?\d{5,}\b", spread, text)
