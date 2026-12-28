"""German speech. The last two tests need the speech model: webpilot voice setup."""

from __future__ import annotations

import io
import wave
from pathlib import Path

import pytest

from evals.voice.score import FIXED, load_sentences, values_right, word_errors
from webpilot.voice.asr import MOST_SECONDS, Listener, VoiceError
from webpilot.voice.spoken import for_speech, is_yes, number, tidy

needs_model = pytest.mark.skipif(
    not Listener().installed(), reason="needs the speech model: webpilot voice setup"
)


@pytest.mark.parametrize(
    ("said", "written"),
    [
        ("am vierzehnten März zweitausendsiebenundzwanzig um", "am 14.03.2027 um"),
        ("geboren am 14. März 1996 in Kassel", "geboren am 14.03.1996 in Kassel"),
        ("am ersten Februar", "am 01.02."),
        ("am dritten vierten neunzehnhundertneunzig", "am 03.04.1990"),
        ("am achten August einziehen", "am 08.08. einziehen"),
        ("am siebten Mai", "am 07.05."),
        ("am einunddreißigsten Dezember", "am 31.12."),
        ("Beginn 1. 2. 2027", "Beginn 01.02.2027"),
        ("am 40. März", "am 40. März"),
        ("acht null drei drei eins München", "80331 München"),
        ("PLZ 8 0 3 3 1", "PLZ 80331"),
        ("zwo null null neun neun Hamburg", "20099 Hamburg"),
        ("verdiene 3.600 Euro", "verdiene 3600 Euro"),
        ("in 80 331 München", "in 80331 München"),
        ("Zimmer 12 345 Euro", "Zimmer 12345 Euro"),
        ("Meier, M wie Martha, E wie Emil, Y wie Ypsilon, E wie Emil, R wie Richard", "Meyer"),
        ("H wie Heinrich O wie Otto doppel F wie Friedrich", "Hoff"),
        ("Kohl, KW Kaufmann, O wie Otto, H.W. Heinrich, L wie Ludwig", "Kohl"),
        ("in wie Martha, E wie Emil", "Me"),
        ("Ich habe zwei Kinder, eins ist drei", "Ich habe zwei Kinder, eins ist drei"),
        ("Das ist so wie immer", "Das ist so wie immer"),
    ],
)
def test_spoken_german_becomes_what_a_form_needs(said: str, written: str) -> None:
    assert tidy(said) == written
    assert tidy(written) == written


def test_numbers() -> None:
    assert number("neunzehnhundertsechsundneunzig") == 1996
    assert number("zweitausendundeins") == 2001
    assert number("einundzwanzig") == 21
    assert number("tausend") == 1000
    assert number("Hundertwasser") is None
    assert number("Tausendsassa") is None


def test_only_a_clear_yes_counts() -> None:
    for yes in ("Ja.", "ja, bitte!", "Ja, das stimmt so.", "Jawohl"):
        assert is_yes(yes), yes
    for no in ("", "Nein.", "Ja, aber erst morgen", "Ja nein", "Naja", "Das ist nicht richtig"):
        assert not is_yes(no), no


def test_long_numbers_are_read_digit_by_digit() -> None:
    text = "Am 14.03.1996 in 80331 mit DE89 3704 0044 0532 0130 00"
    assert for_speech(text) == (
        "Am 14. März 1996 in 8 0 3 3 1 mit D E 8 9 3 7 0 4 0 0 4 4 0 5 3 2 0 1 3 0 0 0"
    )


def test_scoring() -> None:
    assert word_errors(["a", "b", "c", "d"], ["a", "x", "c", "d", "e"]) == 2
    sentences = load_sentences()
    assert len(sentences) == 50
    for sentence in sentences:
        assert values_right(sentence, tidy(sentence.say)), sentence.id
    assert not values_right(sentences[0], "Mozartstraße 9 in 80333 München")


@needs_model
def test_ten_fixed_recordings_of_a_computer_voice() -> None:
    listener = Listener()
    sentences = {sentence.id: sentence for sentence in load_sentences()}
    files = sorted(FIXED.glob("*.ogg"))
    assert len(files) == 10
    heard = {file.stem: listener.hear(file.read_bytes()).text for file in files}
    right = [name for name, text in heard.items() if values_right(sentences[name], text)]
    assert len(right) >= 8, heard


@needs_model
def test_bad_recordings() -> None:
    listener = Listener()
    for recording in (b"", b"no sound" * 100):
        with pytest.raises(VoiceError, match="not a recording"):
            listener.hear(recording)
    with pytest.raises(VoiceError, match="less than"):
        listener.hear(silence(MOST_SECONDS + 5))
    assert listener.hear(silence(2)).text == ""


def silence(seconds: int) -> bytes:
    sound = io.BytesIO()
    with wave.open(sound, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(8_000)
        file.writeframes(bytes(16_000 * seconds))
    return sound.getvalue()


def test_a_missing_model_is_explained(tmp_path: Path) -> None:
    assert not Listener(folder=tmp_path).installed()
    with pytest.raises(VoiceError, match=r"voice setup|group voice"):
        Listener(folder=tmp_path).hear(silence(1))
