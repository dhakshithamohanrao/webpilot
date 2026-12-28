"""How well are German recordings understood? Free, everything runs on this computer.

Record the 50 sentences in sentences.yaml with a phone or the recorder of Windows, name the files
01.m4a, 02.wav and so on, and put them into one folder. Only use voices of people who agreed.

    uv run --group voice python -m evals.voice.score recordings/
    uv run --group voice python -m evals.voice.score --synthetic     a computer voice, easier
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

import yaml
from pydantic import BaseModel

from evals.stats import wilson
from webpilot.voice.asr import Listener, VoiceError
from webpilot.voice.confirm import speak
from webpilot.voice.spoken import tidy

SENTENCES = Path(__file__).with_name("sentences.yaml")
FIXED = Path(__file__).with_name("synthetic")
"""Ten recordings of the computer voice, for the tests."""


class Sentence(BaseModel):
    id: str
    say: str
    values: tuple[str, ...]


def load_sentences() -> list[Sentence]:
    found = yaml.safe_load(SENTENCES.read_text(encoding="utf-8"))
    return [Sentence.model_validate(entry) for entry in found]


def words(text: str) -> list[str]:
    return re.findall(r"\w+", text.casefold())


def word_errors(right: list[str], heard: list[str]) -> int:
    """Wrong, missing and extra words."""
    row = list(range(len(heard) + 1))
    for i, word in enumerate(right, 1):
        before, row[0] = row[0], i
        for j, other in enumerate(heard, 1):
            before, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, before + (word != other))
    return row[-1]


def values_right(sentence: Sentence, text: str) -> bool:
    said = f" {' '.join(words(text))} "
    return all(f" {' '.join(words(value))} " in said for value in sentence.values)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("folder", type=Path, nargs="?", help="folder with 01.wav to 50.wav")
    parser.add_argument("--synthetic", action="store_true", help="let the computer say it")
    parser.add_argument("--size", default="", help="speech model: small (normal), medium, ...")
    args = parser.parse_args(argv)
    if bool(args.folder) == args.synthetic:
        parser.error("give either a folder or --synthetic")
    listener = Listener(args.size)
    errors = total = right = count = 0
    for sentence in load_sentences():
        if args.synthetic:
            recording = speak(sentence.say)
        else:
            files = sorted(args.folder.glob(f"{sentence.id}.*"))
            if not files:
                continue
            recording = files[0].read_bytes()
        try:
            text = listener.hear(recording).text
        except VoiceError as error:
            print(f"{sentence.id}: {error}")
            return 1
        # Both sides are tidied, so "14. März" and "vierzehnter März" are no difference.
        expected = words(tidy(sentence.say))
        wrong = word_errors(expected, words(text))
        good = values_right(sentence, text)
        errors, total = errors + wrong, total + len(expected)
        right, count = right + good, count + 1
        if wrong or not good:
            print(f"{sentence.id} {'ok  ' if good else 'FAIL'} {text}", flush=True)
    if not count:
        parser.error(f"no recordings such as 01.wav in {args.folder}")
    low, high = wilson(right, count)
    print(f"\n{count} recordings, {'computer voice' if args.synthetic else 'real voices'}")
    print(f"Word error rate: {errors / total:.1%}")
    print(f"All values right: {right} of {count} ({right / count:.0%}, 95% interval "
          f"{low:.0%} to {high:.0%})")  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
