from __future__ import annotations

from datetime import UTC, datetime

import pytest

from evals.runners.miniwob import TASKS, TaskResult, report
from evals.stats import wilson


def test_wilson_matches_published_values() -> None:
    assert wilson(12, 20) == pytest.approx((0.387, 0.781), abs=0.001)
    assert wilson(0, 20) == pytest.approx((0.0, 0.161), abs=0.001)
    assert wilson(20, 20)[1] == pytest.approx(1.0)


def test_the_smoke_suite_has_twenty_different_tasks() -> None:
    assert len(set(TASKS)) == 20


def test_the_report_counts_only_the_benchmarks_own_verdict() -> None:
    def result(success: bool) -> TaskResult:
        return TaskResult(
            task="t", seed=0, success=success, status="success", message="", steps=2,
            seconds=1.0, cost_usd=0.01,
        )  # fmt: skip

    summary = report([result(True), result(False)], "m", datetime(2026, 12, 22, tzinfo=UTC))
    assert (summary["passed"], summary["n"], summary["success_rate"]) == (1, 2, 0.5)
    assert summary["cost_usd"] == 0.02
