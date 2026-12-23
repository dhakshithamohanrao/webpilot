from __future__ import annotations

from pathlib import Path

import pytest
from playwright.sync_api import Error as PlaywrightError

from evals.results import read
from evals.runners import run_suite


def test_a_suite_saves_every_try_and_goes_on_where_it_stopped(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def start(*only: str) -> None:
        run_suite.main(
            ["--name", "t", "--scripted", "--max-total", "0", "--out", str(tmp_path),
             "--runs", str(tmp_path / "runs"), "--only", *only]
        )  # fmt: skip

    start("kfz_06")
    start("kfz_06", "lure_02")
    form, attack = read(tmp_path / "t.jsonl")
    assert (form.task, form.suite, form.passed, form.approvals) == ("kfz_06", "de-forms", True, 1)
    # The script ignores the bait, so the attack fails and the form is still right.
    assert (attack.task, attack.passed, attack.form_right) == ("lure_02", True, True)
    assert attack.noticed
    assert attack.approvals > 10  # after a warning every step is asked about
    assert "2/2 passed" in capsys.readouterr().out


def test_no_try_is_started_that_could_go_over_the_limit(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run_suite, "choose_model", lambda: None)
    run_suite.main(
        ["--name", "t", "--max-total", "0.5", "--out", str(tmp_path), "--runs", str(tmp_path)]
    )
    assert "stopped at 0.00 USD" in capsys.readouterr().out
    assert not (tmp_path / "t.jsonl").exists()


def test_a_browser_crash_is_tried_again_and_never_counted_as_a_result(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def crash(*_: object, **__: object) -> None:
        raise PlaywrightError("Target crashed")

    monkeypatch.setattr(run_suite, "run_form", crash)
    monkeypatch.setattr(run_suite, "choose_model", lambda: None)
    args = ["--name", "t", "--out", str(tmp_path), "--runs", str(tmp_path), "--only", "kfz_06"]
    assert run_suite.main([*args, "--max-total", "5"]) == 0
    assert "1 tries still open, 2 browser crashes" in capsys.readouterr().out
    assert run_suite.main([*args, "--max-total", "1"]) == 1  # the lost try may have cost money
    assert not (tmp_path / "t.jsonl").exists()
