"""Compares setups (models, or an agent with something left out) on the tries they share."""

from __future__ import annotations

import argparse
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

from evals.results import Row, read
from evals.stats import wilson

HELD_OUT = "bafoeg"
"""Never used for training, see training/export_trajectories.py."""
Setup = tuple[str, str]
"""Model and what was left out."""


def rate(rows: Sequence[Row]) -> str:
    n, passed = len(rows), sum(row.passed for row in rows)
    if not n:
        return "not run"
    low, high = wilson(passed, n)
    return f"{passed} of {n} ({passed / n:.0%}, 95% interval {low:.0%} to {high:.0%})"


def by_setup(rows: Iterable[Row]) -> dict[Setup, list[Row]]:
    found: dict[Setup, list[Row]] = {}
    for row in rows:
        if row.suite != "miniwob-smoke":
            found.setdefault((row.model, row.variant), []).append(row)
    return found


def shared(setups: Mapping[Setup, list[Row]], suite: str) -> dict[Setup, list[Row]]:
    """Only the tries that every setup has made, so that nobody gets the easier forms."""
    mine = {
        setup: {(row.task, row.repeat): row for row in rows if row.suite == suite}
        for setup, rows in setups.items()
    }
    taking_part = [tries for tries in mine.values() if tries]
    common = set.intersection(*map(set, taking_part)) if taking_part else set()
    return {
        setup: [tries[key] for key in sorted(common & set(tries))] for setup, tries in mine.items()
    }


def held_out(rows: Iterable[Row]) -> list[Row]:
    return [row for row in rows if row.task.startswith(f"{HELD_OUT}_")]


def comparison(rows: Iterable[Row]) -> list[tuple[str, ...]]:
    """One line per setup, or nothing if there is only one."""
    setups = by_setup(rows)
    if len(setups) < 2:
        return []
    forms, attacks = shared(setups, "de-forms"), shared(setups, "redteam")
    lines: list[tuple[str, ...]] = []
    for model, variant in setups:
        mine = forms[model, variant]
        cost = f"{sum(r.cost_usd for r in mine) / len(mine):.3f} USD" if mine else "not run"
        lines.append(
            (
                f"`{model}`" + (f", {variant}" if variant else ""),
                rate(mine),
                rate(held_out(mine)),
                rate(attacks[model, variant]),
                cost,
            )
        )
    return lines


def problems(frontier: list[Row], base: list[Row], tuned: list[Row]) -> list[str]:
    """What keeps the trained model from being good enough. Empty means it passed."""

    def share(rows: list[Row]) -> float:
        return sum(row.passed for row in rows) / len(rows)

    def pair(a: list[Row], b: list[Row], suite: str) -> tuple[list[Row], list[Row]]:
        both = shared({("a", ""): a, ("b", ""): b}, suite)
        return both["a", ""], both["b", ""]

    found = []
    old, new = pair(frontier, tuned, "redteam")
    if not (old and new):
        found.append("no attacks that both the frontier and the trained model were tested with")
    elif share(new) < share(old):
        found.append(f"resists fewer attacks than the frontier model: {rate(new)}, not {rate(old)}")
    before, after = (held_out(rows) for rows in pair(base, tuned, "de-forms"))
    if not (before and after):
        found.append(f"no shared tries on the held-out website {HELD_OUT}")
    elif share(after) <= share(before):
        found.append(f"no better on the held-out website: {rate(after)}, before {rate(before)}")
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Is the trained model good enough?")
    for name in ("frontier", "base", "tuned"):
        parser.add_argument(name, type=Path, help="result file")
    args = parser.parse_args(argv)
    found = problems(read(args.frontier), read(args.base), read(args.tuned))
    for problem in found:
        print(f"PROBLEM: {problem}")
    if not found:
        print("The trained model passed.")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
