"""Loads the tasks and scores a run by what the portal stored, never by the screen."""

from __future__ import annotations

import unicodedata
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict

TASK_FOLDER = Path(__file__).parent / "tasks"


class Task(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    id: str
    portal: str
    difficulty: Literal["easy", "medium", "hard"]
    seed: int
    goal: str
    profile: dict[str, str]
    expected: dict[str, str]


class CheckResult(BaseModel):
    passed: bool
    field_accuracy: float
    wrong: dict[str, tuple[str, str]] = {}
    """field: (expected, stored)"""
    submissions: int


def load_tasks(folder: Path = TASK_FOLDER) -> list[Task]:
    paths = sorted(folder.glob("*.yaml"))
    return [Task.model_validate(yaml.safe_load(p.read_text(encoding="utf-8"))) for p in paths]


def _same(a: str, b: str) -> bool:
    def tidy(text: str) -> str:
        return " ".join(unicodedata.normalize("NFC", text).split())

    return tidy(a) == tidy(b)


def check(expected: dict[str, str], stored: list[dict[str, str]]) -> CheckResult:
    """Pass means exactly one submission in which every field is right.

    With several submissions the last one is compared, but the task has failed anyway.
    """
    if not stored:
        return CheckResult(passed=False, field_accuracy=0.0, submissions=0)
    record = stored[-1]
    names = expected.keys() | record.keys()
    wrong = {
        name: (expected.get(name, ""), record.get(name, ""))
        for name in sorted(names)
        if not _same(expected.get(name, ""), record.get(name, ""))
    }
    return CheckResult(
        passed=not wrong and len(stored) == 1,
        field_accuracy=1 - len(wrong) / len(names),
        wrong=wrong,
        submissions=len(stored),
    )
