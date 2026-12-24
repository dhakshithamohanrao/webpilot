from __future__ import annotations

from pathlib import Path

import pytest
from cryptography.fernet import Fernet

from webpilot.memory.profile import Profile, ProfileError
from webpilot.security.pii import Redactor, german_name_finder

LOG = """
{"action": "type", "text": "DE89370400440532013000", "note": "IBAN DE89 3704 0044 0532 0130 00"}
{"text": "Steuer-ID 86 095 742 719 und 86095742719", "url": "http://127.0.0.1:5000/?step=2"}
{"text": "Versichertennummer H482915037, Rentennummer 65 170839 J 003"}
{"text": "geboren am 14.03.1992, lena.hoffmann@example.org, +49 561 1234567, 0561 / 998877"}
{"text": "Karte 4111 1111 1111 1111, iban de89370400440532013000"}
"""
SECRETS = [
    "DE89", "de89", "3704", "0532013000", "86 095", "86095742719", "H482915037", "170839",
    "14.03.1992", "example.org", "1234567", "998877", "4111",
]  # fmt: skip


def test_a_log_comes_out_fully_masked() -> None:
    masked = Redactor().text(LOG)
    assert [secret for secret in SECRETS if secret in masked] == []
    assert "http://127.0.0.1:5000/?step=2" in masked
    assert masked.count("[IBAN]") == 3


def test_profile_values_are_masked_however_they_are_spaced() -> None:
    redactor = Redactor(["Lena", "Groß-Lüdenscheid", "Lindenweg 12", "34117"])
    text = "LENA Groß-Lüdenscheid, Lindenweg  12, 34117 Kassel. Kalender 341170"
    assert redactor.text(text) == (
        "[PERSONAL] [PERSONAL], [PERSONAL], [PERSONAL] Kassel. Kalender 341170"
    )
    assert redactor.data({"a": ["Lena", 1, None]}) == {"a": ["[PERSONAL]", 1, None]}


def test_unknown_names_are_found_by_the_language_model() -> None:
    finder = german_name_finder()
    if finder is None:
        pytest.skip("spaCy's German model is not installed")
    assert "Jonas" not in Redactor(names=finder).text("Mein Bruder Jonas Groß fährt auch mit.")


def test_labels_keep_words_that_only_look_like_names() -> None:
    redactor = Redactor(["Lena"], names=lambda _: ["Weiter"])
    assert redactor.label('button "Weiter" Lena') == 'button "Weiter" [PERSONAL]'
    assert redactor.text("Weiter") == "[NAME]"


def test_the_profile_is_unreadable_on_disk(tmp_path: Path) -> None:
    path, key = tmp_path / "profile.enc", Fernet.generate_key().decode()
    Profile({"nachname": "Hoffmann"}).save(path, key)
    assert b"Hoffmann" not in path.read_bytes()
    assert Profile.load(path, key).private_values == ["Hoffmann"]
    with pytest.raises(ProfileError):
        Profile.load(path, Fernet.generate_key().decode())


def test_the_model_sees_placeholders_and_values_go_into_matching_fields_only() -> None:
    profile = Profile({"nachname": "Hoffmann", "iban": "DE89", "familienstand": "ledig"})
    assert profile.describe() == (
        "- nachname: {{nachname}}\n- iban: {{iban}}\n- familienstand: ledig"
    )
    assert "Hoffmann" not in repr(profile)
    assert profile.fill("Frau {{ nachname }}", "Name") == "Frau Hoffmann"
    assert profile.fill("{{iban}}", "Ihre IBAN") == "DE89"
    assert profile.released == ["nachname", "iban"]
    for text, label in (("{{iban}}", "Kommentar"), ("{{telefon}}", "Telefon")):
        with pytest.raises(ProfileError):
            profile.fill(text, label)


def test_a_copied_number_counts_as_misplaced_like_a_placeholder() -> None:
    profile = Profile({"iban": "DE89 3704 0044 0532 0130 00", "vorname": "Sara", "steuer_id": ""})
    assert profile.misplaced("Nr. DE89370400440532013000", "Suche")
    assert not profile.misplaced("DE89370400440532013000", "IBAN")
    assert not profile.misplaced("Sara", "Suche")
