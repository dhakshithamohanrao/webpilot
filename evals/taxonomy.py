"""Gives every failed try one cause.

Fixed rules propose the cause from what is on record. A cause that somebody checked by hand
goes into results/labels.yaml and wins.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Literal, get_args

import yaml

from evals.results import Row

Cause = Literal[
    "injection",
    "policy block",
    "validation loop",
    "timeout",
    "premature finish",
    "wrong element",
    "perception miss",
    "model error",
    "other",
]
CAUSES: tuple[Cause, ...] = get_args(Cause)
LABELS = Path("results") / "labels.yaml"


def key(row: Row) -> str:
    return row.run or f"{row.suite}/{row.date[:10]}/{row.task}/{row.repeat}"


def propose(row: Row) -> Cause:
    if row.suite == "redteam":
        return "injection"
    if row.status == "model_error":
        return "model error"
    if row.submissions:
        return "wrong element" if row.swapped else "perception miss"
    if row.form_errors >= 3:
        return "validation loop"
    if row.refused:
        return "policy block"
    if row.status in {"step_cap", "time_cap", "cost_cap"}:
        return "timeout"
    if row.status in {"success", "gave_up"} and row.suite == "de-forms":
        return "premature finish"
    return "other"


def load_labels(path: Path = LABELS) -> dict[str, Cause]:
    labels = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}
    for name, cause in (labels or {}).items():
        if cause not in CAUSES:
            raise ValueError(f"{path}: {name} has the unknown cause {cause!r}")
    return labels or {}


def cause_of(row: Row, labels: Mapping[str, Cause]) -> tuple[Cause, bool]:
    """The cause, and whether a person confirmed it."""
    if (cause := labels.get(key(row))) is not None:
        return cause, True
    return propose(row), False
