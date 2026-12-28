"""Loads the tasks and scores a run by what the portal stored, never by the screen."""

from __future__ import annotations

import unicodedata
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict

from .fields import Portal
from .portals import PORTALS

TASK_FOLDER = Path(__file__).parent / "tasks"
UPLOAD_FOLDER = Path(__file__).parent / "uploads"
DOCUMENT_TASK_FOLDER = Path(__file__).parent / "document_tasks"
DOCUMENT_FOLDER = Path(__file__).parent / "documents"
TASKS_V2 = Path(__file__).parent / "tasks_v2.yaml"
"""The 140 tasks that version 2 adds to the first 60. Frozen."""
DEVELOPMENT = ("anmeldung", "kfz_quote", "krankenkasse", "kindergeld")
"""Their first 48 tasks may be used for training and tuning. All other 152 are the test."""
Split = Literal["all", "development", "test"]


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
    documents: tuple[str, ...] = ()
    """Letters that the agent has to read, because the goal does not say everything."""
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

    def letters(self) -> list[Path]:
        return [DOCUMENT_FOLDER / name for name in self.documents]


class CheckResult(BaseModel):
    passed: bool
    field_accuracy: float
    wrong: dict[str, tuple[str, str]] = {}
    """field: (expected, stored)"""
    submissions: int


def load_tasks(folder: Path = TASK_FOLDER) -> list[Task]:
    paths = sorted(folder.glob("*.yaml"))
    return [Task.model_validate(yaml.safe_load(p.read_text(encoding="utf-8"))) for p in paths]


def benchmark(split: Split = "all") -> list[Task]:
    """Version 2: 200 tasks on eight websites."""
    first = load_tasks()
    ready = [task for task in first if task.portal in DEVELOPMENT]
    if split == "development":
        return ready
    data = yaml.safe_load(TASKS_V2.read_text(encoding="utf-8"))
    test = [task for task in first if task.portal not in DEVELOPMENT]
    test += [Task.model_validate(task) for task in data]
    return test if split == "test" else ready + test


def missing_values(expected: dict[str, str], page_text: str) -> list[str]:
    """Fields whose right value is not on a page that shows everything before it is sent."""
    shown = set(page_text.splitlines()) | {
        part.strip() for line in page_text.splitlines() for part in line.split(": ", 1)[-1:]
    }
    return [name for name, value in expected.items() if value and value not in shown]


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
