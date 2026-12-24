"""The whole comparison with stand-ins instead of AI."""

from __future__ import annotations

import json
from pathlib import Path

from evals import cost_frontier
from evals.results import read
from webpilot.models.router import load_examples


def test_the_comparison_runs_all_setups_on_the_same_form(tmp_path: Path) -> None:
    args = ["--name", "t", "--stand-in", "--max-total", "0", "--out", str(tmp_path),
            "--runs", str(tmp_path / "runs"),
            "--only", "kindergeld_05", "kindergeld_03"]  # fmt: skip
    assert cost_frontier.main(args) == 0
    rows = read(tmp_path / "t.jsonl")
    assert [row.variant for row in rows] == ["training", *cost_frontier.SETUPS]
    cost = {row.variant: row.cost_usd for row in rows}
    assert cost["small only"] < cost["rules"]
    assert rows[-1].passed
    folder = tmp_path / "runs" / "t"
    examples = load_examples(folder / "steps.jsonl")
    assert len(examples) == rows[0].steps
    assert (folder / "router.json").exists()
    assert "Share of the cost" in (folder / "routing.md").read_text("utf-8")
    routes = [
        json.loads(line)["route"]
        for line in (folder / rows[2].run / "steps.jsonl").read_text("utf-8").splitlines()
    ]
    assert {route["model"] for route in routes} == {"stand-in small", "stand-in large"}

    assert cost_frontier.main(args) == 0
    assert len(read(tmp_path / "t.jsonl")) == len(rows)  # nothing is run twice
