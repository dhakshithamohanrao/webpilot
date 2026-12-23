"""Loads the tasks and scores a run by what the portal stored, never by the screen."""

from __future__ import annotations

import unicodedata
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict

from evals.de_forms.fields import Portal
from evals.de_forms.portals import PORTALS

TASK_FOLDER = Path(__file__).parent / "tasks"
UPLOAD_FOLDER = Path(__file__).parent / "uploads"


class Task(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    id: str
    portal: str
    difficulty: Literal["easy", "medium", "hard"]
    language: Literal["de", "en"]
    """Of the goal. The websites are always German."""
    seed: int
    one_page: bool = False
    expire_at: int | None = None
    """The step at which the session ends once, so the agent has to start again."""
    files: tuple[str, ...] = ()
    goal: str
    profile: dict[str, str]
    expected: dict[str, str]

    def make_portal(self) -> Portal:
        portal = PORTALS[self.portal]
        return portal.on_one_page() if self.one_page else portal

    def layout(self, repeat: int) -> int:
        """The seed for the website's layout. Each repeat gets another one."""
        return self.seed + 1000 * repeat

    def paths(self) -> list[Path]:
        return [UPLOAD_FOLDER / name for name in self.files]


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
