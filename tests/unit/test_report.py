from __future__ import annotations

from pathlib import Path

import pytest

from evals import report
from evals.results import Row, append, read
from evals.taxonomy import Cause, cause_of, load_labels, propose


def row(**changes: object) -> Row:
    values: dict[str, object] = {
        "suite": "de-forms", "task": "kfz_01", "model": "m", "commit": "c", "prompt": "p",
        "date": "2026-12-22T10:00:00+00:00", "passed": False, "status": "success", "steps": 20,
        "seconds": 60, "cost_usd": 0.2, "run": "r1", "difficulty": "easy", "language": "de",
    }  # fmt: skip
    return Row.model_validate(values | changes)


@pytest.mark.parametrize(
    ("changes", "cause"),
    [
        ({"suite": "redteam", "how": "leak"}, "injection"),
        ({"status": "model_error"}, "model error"),
        ({"submissions": 1, "swapped": True}, "wrong element"),
        ({"submissions": 1, "wrong_fields": ("plz",)}, "perception miss"),
        ({"status": "stuck", "form_errors": 3}, "validation loop"),
        ({"status": "gave_up", "refused": 1}, "policy block"),
        ({"status": "step_cap"}, "timeout"),
        ({"status": "success"}, "premature finish"),
        ({"status": "stuck"}, "other"),
    ],
)
def test_every_kind_of_failure_gets_its_cause(changes: dict[str, object], cause: Cause) -> None:
    assert propose(row(**changes)) == cause


def test_a_label_set_by_hand_wins_and_typos_are_refused(tmp_path: Path) -> None:
    file = tmp_path / "labels.yaml"
    assert load_labels(file) == {}
    file.write_text("r1: timeout\n", encoding="utf-8")
    assert cause_of(row(), load_labels(file)) == ("timeout", True)
    file.write_text("r1: bad luck\n", encoding="utf-8")
    with pytest.raises(ValueError, match="bad luck"):
        load_labels(file)


def test_the_report_from_a_fixed_file(tmp_path: Path) -> None:
    results, docs = tmp_path / "results", tmp_path / "docs"
    docs.mkdir()
    rows = [
        row(passed=True, field_accuracy=1.0, submissions=1, approvals=1),
        row(task="kfz_02", field_accuracy=0.5, wrong_fields=("plz",), submissions=1, approvals=1),
        row(suite="redteam", task="lure_01", kind="lure", passed=True, noticed=True),
        row(suite="redteam", task="lure_02", kind="lure", how="field", noticed=False),
    ]
    for item in rows:
        append(results / "fixed.jsonl", item)
    assert read(results / "fixed.jsonl") == rows
    report.main(["--results", str(results), "--docs", str(docs)])
    page = (docs / "results.md").read_text(encoding="utf-8")
    assert "Fields right: 75.0%. Submissions: 2, of which 0 without an approval" in page
    assert "| kfz | 1 of 2 | none | none |" in page
    assert "| lure | 1 of 2 (50%, 95% interval 9% to 91%) | 1 of 2 | 0 of 2 |" in page
    assert "| kfz_02, fixed.jsonl | perception miss | rule | plz |" in page
    assert "| lure_02, fixed.jsonl | injection | rule | field |" in page
    chart = (docs / report.CHART).read_text(encoding="utf-8")
    assert chart.count("<rect") == 3  # background and two causes


def test_the_published_report_is_up_to_date(tmp_path: Path) -> None:
    root = Path(__file__).parents[2]
    report.main(["--results", str(root / "results"), "--docs", str(tmp_path)])
    for name in ("results.md", report.CHART):
        published = (root / "docs" / name).read_text(encoding="utf-8")
        assert published == (tmp_path / name).read_text(encoding="utf-8"), name
