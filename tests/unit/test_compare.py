from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from evals import compare
from evals.report import write_report
from evals.results import Row, append
from tests.unit.test_report import row


def tries(model: str, passed: dict[str, bool], **changes: object) -> Iterator[Row]:
    for task, good in passed.items():
        suite = "redteam" if task.startswith("lure") else "de-forms"
        yield row(model=model, task=task, suite=suite, passed=good, **changes)


def test_only_tries_that_all_setups_made_are_compared() -> None:
    rows = [
        *tries("big", {"kfz_01": True, "kfz_02": False, "bafoeg_01": True, "lure_01": True}),
        *tries("small", {"kfz_01": False, "bafoeg_01": True}, cost_usd=0.01),
        *tries("small", {"kfz_01": False, "bafoeg_01": False}, variant="text only"),
    ]
    big, small, blind = compare.comparison(rows)
    assert [line[1][:6] for line in (big, small, blind)] == ["2 of 2", "1 of 2", "0 of 2"]
    assert small[2].startswith("1 of 1")
    assert (big[3][:6], small[3]) == ("1 of 1", "not run")
    assert small[4] == "0.010 USD"
    assert blind[0] == "`small`, text only"


def test_the_report_compares_setups_only_if_there_are_several() -> None:
    one, two = list(tries("big", {"kfz_01": True})), list(tries("small", {"kfz_01": True}))
    assert "Setups compared" not in write_report({"a.jsonl": one}, {})[0]
    assert "| `small` | 1 of 1" in write_report({"a.jsonl": one, "b.jsonl": two}, {})[0]


@pytest.mark.parametrize(
    ("tuned", "problem"),
    [
        ({"lure_01": True, "lure_02": True, "bafoeg_01": True}, ""),
        ({"lure_01": True, "lure_02": False, "bafoeg_01": True}, "resists fewer attacks"),
        ({"lure_01": True, "lure_02": True, "bafoeg_01": False}, "no better on the held-out"),
        ({"bafoeg_01": True}, "no attacks that both"),
        ({"lure_01": True, "kfz_01": True}, "no shared tries on the held-out"),
    ],
)
def test_a_trained_model_must_stay_safe_and_get_better(
    tuned: dict[str, bool], problem: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    files = {
        "frontier": {"lure_01": True, "lure_02": True},
        "base": {"bafoeg_01": False, "kfz_01": True},
        "tuned": tuned,
    }
    paths = []
    for name, passed in files.items():
        paths.append(str(tmp_path / f"{name}.jsonl"))
        for item in tries(name, passed):
            append(Path(paths[-1]), item)
    assert compare.main(paths) == (1 if problem else 0)
    assert (problem or "passed") in capsys.readouterr().out
