"""Turns recorded runs into training examples: picture, page, goal and history in, action out.

Only steps that worked, from runs that ended with a correct form, are used. One whole website is
left out, so that the tests can show whether the model learned to fill in forms or only these forms.
"""

from __future__ import annotations

import argparse
import json
import shutil
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from evals.compare import HELD_OUT
from webpilot.agent.prompts import load
from webpilot.models.base import Proposal
from webpilot.models.structured import action_prompt

FIRST_TRAINING_REPEAT = 100
"""Layouts below this number are kept for the tests."""
_PLAN_STEPS = 4


def usable(recording: dict[str, Any], held_out: str) -> str:
    """Why a run cannot be used, or an empty string."""
    if recording["portal"] == held_out:
        return "held-out website"
    if recording["suite"] != "de-forms":
        return "attacked page"
    if not recording["passed"]:
        return "failed run"
    if recording["repeat"] < FIRST_TRAINING_REPEAT:
        return "layout reserved for the tests"
    if recording["variant"]:
        return "comparison run"
    return ""


def examples(recording: dict[str, Any]) -> Iterator[tuple[dict[str, Any], str]]:
    """Each example with the name of its picture."""
    steps = [step for step in recording["steps"] if step.get("ok")]
    for number, step in enumerate(steps):
        proposal = Proposal.model_validate(step["proposal"])
        if recording["model"] == "scripted":  # fixed steps have no plan: use what came next
            coming = [later["proposal"]["action"]["reason"] for later in steps[number:]]
            proposal = proposal.model_copy(update={"plan": coming[:_PLAN_STEPS]})
        question = action_prompt(step["goal"], step["page"], step["history"])
        yield (
            {
                "prompt": [
                    {"role": "system", "content": [_text(load("system"))]},
                    {"role": "user", "content": [{"type": "image"}, _text(question)]},
                ],
                "completion": [
                    {"role": "assistant", "content": [_text(proposal.model_dump_json())]}
                ],
                "task": recording["task"],
                "portal": recording["portal"],
                "teacher": recording["model"],
            },
            step["image"],
        )


def _text(text: str) -> dict[str, str]:
    return {"type": "text", "text": text}


def export(source: Path, out: Path, held_out: str = HELD_OUT) -> tuple[int, Counter[str]]:
    """Writes `train.jsonl` and the pictures. Returns the number of examples and of skipped runs."""
    pictures = out / "images"
    shutil.rmtree(pictures, ignore_errors=True)
    pictures.mkdir(parents=True)
    count, skipped = 0, Counter[str]()
    with (out / "train.jsonl").open("w", encoding="utf-8", newline="\n") as file:
        for path in sorted(source.rglob("recording.json")):
            recording = json.loads(path.read_text(encoding="utf-8"))
            if why := usable(recording, held_out):
                skipped[why] += 1
                continue
            for example, picture in examples(recording):
                name = f"{count:06d}.png"
                shutil.copyfile(path.parent / picture, pictures / name)
                example["images"] = [f"images/{name}"]
                file.write(json.dumps(example, ensure_ascii=False) + "\n")
                count += 1
    return count, skipped


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="the folder given to run_suite --record")
    parser.add_argument("out", type=Path)
    parser.add_argument("--held-out", default=HELD_OUT, help="website that is left out")
    args = parser.parse_args(argv)
    count, skipped = export(args.source, args.out, args.held_out)
    print(f"{count} examples in {args.out / 'train.jsonl'}")
    for why, number in skipped.most_common():
        print(f"left out: {number} runs ({why})")
    return 0 if count else 1


if __name__ == "__main__":
    raise SystemExit(main())
