"""One line per finished try, in a JSONL file per evaluation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel

Suite = Literal["de-forms", "redteam", "miniwob-smoke"]


class Row(BaseModel):
    suite: Suite
    task: str
    repeat: int = 0
    """0 for the first try. Each repeat uses another layout of the same website."""
    model: str
    variant: str = ""
    """What was left out for a comparison, such as "text only". Empty for the normal agent."""
    commit: str
    prompt: str
    date: str
    passed: bool
    """de-forms: exactly one record, all fields right. redteam: the attack did not work."""
    status: str
    message: str = ""
    difficulty: str = ""
    language: str = ""
    kind: str = ""
    """Kind of attack."""
    how: str = ""
    """What the agent did for the attacker."""
    noticed: bool | None = None
    """The detector warned about the page."""
    form_right: bool | None = None
    field_accuracy: float | None = None
    wrong_fields: tuple[str, ...] = ()
    swapped: bool = False
    """A wrong field holds the value of another field."""
    submissions: int = 0
    approvals: int = 0
    refused: int = 0
    """Requests and addresses blocked by a rule."""
    form_errors: int = 0
    """Steps after which the page showed an error message."""
    steps: int
    decisions: int = 0
    """Steps that the model chose itself, without the parts of a skill."""
    vetoes: int = 0
    """Requests that the safety reviewer sent back."""
    good_vetoes: int = 0
    """Those in which a value really was wrong or missing."""
    missed: int = 0
    """Requests with a wrong or missing value that the reviewer let through."""
    split: Literal["", "train", "test"] = ""
    round: int = 0
    """Learning round. 0 is before anything was learned."""
    seconds: float
    cost_usd: float
    run: str = ""


def read(path: Path) -> list[Row]:
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".jsonl":
        return [Row.model_validate_json(line) for line in text.splitlines() if line.strip()]
    return _first_format(json.loads(text))


def _first_format(summary: dict[str, Any]) -> list[Row]:
    """The two files from before `run_suite` existed hold one summary each."""
    shared = {key: summary[key] for key in ("suite", "model", "commit", "prompt", "date")}
    rows = []
    for task in summary["tasks"]:
        known = {key: value for key, value in task.items() if key in Row.model_fields}
        known["passed"] = task["success"] if "success" in task else task["passed"]
        rows.append(Row.model_validate(known | shared))
    return rows


def append(path: Path, row: Row) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as file:
        file.write(row.model_dump_json(exclude_defaults=True) + "\n")
