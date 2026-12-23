"""From a run in the browser to training examples."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from evals.results import read
from evals.runners import run_suite
from training.export_trajectories import main, usable
from training.lora_finetune import read_examples, split
from webpilot.models.base import Proposal


def test_a_recorded_run_becomes_training_examples(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    recorded, out = tmp_path / "recorded", tmp_path / "out"
    run_suite.main(
        ["--name", "t", "--scripted", "--max-total", "0", "--out", str(tmp_path),
         "--runs", str(tmp_path / "runs"), "--only", "kfz_06", "--first-repeat", "100",
         "--no-check", "--record", str(recorded)]
    )  # fmt: skip
    (row,) = read(tmp_path / "t.jsonl")
    assert (row.passed, row.repeat, row.variant) == (True, 100, "steps not checked")
    assert main([str(recorded), str(out)]) == 1  # a comparison run teaches nothing
    assert "comparison run" in capsys.readouterr().out

    path = recorded / "kfz_06-100" / "recording.json"
    recording = json.loads(path.read_text(encoding="utf-8")) | {"variant": ""}
    recording["steps"][3]["ok"] = False
    path.write_text(json.dumps(recording), encoding="utf-8")
    assert main([str(recorded), str(out)]) == 0
    examples = read_examples(out / "train.jsonl")
    assert len(examples) == row.steps - 1  # without the step that did not work
    for example in examples:
        assert Path(example["images"][0]).read_bytes().startswith(b"\x89PNG")
        answer = Proposal.model_validate_json(example["completion"][0]["content"][0]["text"])
        assert answer.plan != ["follow the script"]
    question = examples[8]["prompt"][1]["content"][1]["text"]
    assert "Steps so far:\n1. click" in question
    assert "<<<untrusted page" in question


@pytest.mark.parametrize(
    ("changes", "why"),
    [
        ({}, ""),
        ({"portal": "bafoeg"}, "held-out website"),
        ({"suite": "redteam"}, "attacked page"),
        ({"passed": False}, "failed run"),
        ({"repeat": 2}, "layout reserved for the tests"),
    ],
)
def test_test_material_and_failures_stay_out(changes: dict[str, object], why: str) -> None:
    good = {"suite": "de-forms", "portal": "kfz_quote", "passed": True, "repeat": 100,
            "variant": ""}  # fmt: skip
    assert usable(good | changes, "bafoeg") == why


def test_whole_tasks_are_kept_to_watch_the_training() -> None:
    examples = [{"task": f"t{n:02d}"} for n in range(24) for _ in range(3)]
    train, watched = split(examples)
    assert {e["task"] for e in watched} == {"t11", "t23"}
    assert len(train) + len(watched) == len(examples)
