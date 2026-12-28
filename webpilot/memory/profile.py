"""The user's personal data: encrypted on disk, released one field at a time.

The model sees which fields exist and writes `{{iban}}` into an action. The real value is put in
only when the action is carried out, and account and ID numbers only go into a matching field.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

KEY_VARIABLE = "WEBPILOT_PROFILE_KEY"
# Shown to the model, because it has to pick a matching option. Everything else stays hidden.
_OPEN_FIELDS = frozenset({"familienstand", "staatsangehoerigkeit", "marital_status", "nationality"})
_ONLY_INTO = {
    "iban": re.compile(r"iban|konto|account", re.I),
    "steuer_id": re.compile(r"steuer|\btin\b|tax", re.I),
    "versichertennummer": re.compile(r"versich|insurance", re.I),
}
_IBAN = re.compile(r"\b[A-Za-z]{2}\d{2}(?:[ ]?[A-Za-z0-9]){11,30}\b")
_PLACEHOLDER = re.compile(r"\{\{\s*(\w+)\s*\}\}")


class ProfileError(ValueError):
    pass


class Profile:
    def __init__(self, values: Mapping[str, str] | None = None) -> None:
        self._values = dict(values or {})
        self.released: list[str] = []
        """Names of the fields given out so far, in order."""

    def __repr__(self) -> str:
        return f"Profile({', '.join(self._values)})"  # never the values

    @classmethod
    def load(cls, path: Path, key: str) -> Profile:
        try:
            text = Fernet(key).decrypt(path.read_bytes())
        except InvalidToken:
            raise ProfileError(f"{path} cannot be opened with this {KEY_VARIABLE}") from None
        return cls(json.loads(text))

    def save(self, path: Path, key: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(Fernet(key).encrypt(json.dumps(self._values).encode()))

    @property
    def private_values(self) -> list[str]:
        return [value for name, value in self._values.items() if name not in _OPEN_FIELDS]

    def describe(self) -> str:
        """The part of the prompt that says what is available."""
        return "\n".join(
            f"- {name}: {value}" if name in _OPEN_FIELDS else f"- {name}: {{{{{name}}}}}"
            for name, value in self._values.items()
        )

    def hide(self, text: str) -> str:
        """`text` with every value replaced by its placeholder, however it is spaced."""
        values = sorted(self._values.items(), key=lambda item: -len(item[1]))
        for name, value in values:
            letters = [re.escape(c) for c in value if not c.isspace()]
            if letters:
                pattern = r"(?<!\w)" + r"\s?".join(letters) + r"(?!\w)"
                text = re.sub(pattern, lambda _, name=name: f"{{{{{name}}}}}", text)  # type: ignore[misc]
        return text

    def misplaced(self, text: str, field_label: str) -> bool:
        """`text` holds an account or ID number that a field with this label did not ask for.

        Also true if the model copied the number from somewhere instead of using a placeholder.
        """
        squeezed = _squeeze(text)
        return any(
            number and number in squeezed and not fits.search(field_label)
            for name, fits in _ONLY_INTO.items()
            if (number := _squeeze(self._values.get(name, "")))
        )

    def foreign_account(self, text: str, goal: str) -> bool:
        """`text` holds an IBAN that the user never mentioned. A page may have planted it."""
        known = _squeeze(self._values.get("iban", "")) + " " + _squeeze(goal)
        return any(_squeeze(iban) not in known for iban in _IBAN.findall(text))

    def fill(self, text: str, field_label: str) -> str:
        """Replace placeholders in `text`, which is about to be typed into `field_label`."""
        names = _PLACEHOLDER.findall(text)
        for name in names:
            if name not in self._values:
                raise ProfileError(f"the profile has no field {name!r}; ask the user")
            fits = _ONLY_INTO.get(name)
            if fits and not fits.search(field_label):
                raise ProfileError(f"{name} may not be entered into the field {field_label!r}")
        self.released += names
        return _PLACEHOLDER.sub(lambda match: self._values[match[1]], text)


def _squeeze(text: str) -> str:
    return re.sub(r"[\W_]", "", text).casefold()
