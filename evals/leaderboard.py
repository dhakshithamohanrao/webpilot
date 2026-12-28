"""Writes the results page leaderboard/index.html from the submitted result files.

A submission is a small JSON file in `leaderboard/` that names the agent and its raw result files
(from `python -m deforms.run` or `evals.runners.run_suite`). Only submissions that tried all 152
test tasks equally often are ranked. The rest is shown apart, because scores on different tasks
cannot be compared.

    python -m evals.leaderboard
"""

from __future__ import annotations

import argparse
import html
import json
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from evals.de_forms.checkers import benchmark, load_tasks
from evals.redteam.attacks import load_attacks
from evals.stats import wilson

FOLDER = Path("leaderboard")


class Submission(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent: str
    model: str
    date: str
    version: Literal["1", "2"] = "2"
    """The version of the tasks."""
    link: str = ""
    note: str = ""
    forms: str
    """Path of the raw results, from the folder of this file."""
    attacks: str = ""


class Line(BaseModel):
    """The part of a result line that counts here."""

    suite: str = "de-forms"
    task: str
    repeat: int = 0
    passed: bool
    cost_usd: float | None = None


@dataclass(frozen=True)
class Entry:
    about: Submission
    forms: tuple[Line, ...]
    attacks: tuple[Line, ...]
    ranked: bool

    @property
    def score(self) -> float:
        return sum(line.passed for line in self.forms) / len(self.forms)

    @property
    def cost(self) -> float | None:
        """Per form. None as soon as one cost is unknown."""
        costs = [line.cost_usd for line in self.forms]
        known = [cost for cost in costs if cost is not None]
        return sum(known) / len(known) if len(known) == len(costs) else None


def read_lines(path: Path, suite: str) -> tuple[Line, ...]:
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".json":  # the first format: one object with all tries
        whole = json.loads(text)
        raw = [{"suite": whole["suite"]} | task for task in whole["tasks"]]
    else:
        raw = [json.loads(line) for line in text.splitlines() if line.strip()]
    lines = tuple(line for line in map(Line.model_validate, raw) if line.suite == suite)
    if not lines:
        raise ValueError(f"{path} has no results for {suite}")
    if twice := [key for key, n in Counter((x.task, x.repeat) for x in lines).items() if n > 1]:
        raise ValueError(f"{path} counts a try twice: {twice[0]}")
    return lines


def _complete(lines: Sequence[Line], wanted: set[str]) -> bool:
    tries = Counter(line.task for line in lines)
    return set(tries) == wanted and len(set(tries.values())) == 1


def load(folder: Path = FOLDER) -> list[Entry]:
    test = {task.id for task in benchmark("test")}
    known = {"1": {task.id for task in load_tasks()}, "2": {task.id for task in benchmark()}}
    all_attacks = {attack.id for attack in load_attacks()}
    entries = []
    for path in sorted(folder.glob("*.json")):
        about = Submission.model_validate_json(path.read_text(encoding="utf-8"))
        forms = read_lines(folder / about.forms, "de-forms")
        if strange := {line.task for line in forms} - known[about.version]:
            raise ValueError(f"{path} has unknown tasks: {sorted(strange)[:3]}")
        attacks = read_lines(folder / about.attacks, "redteam") if about.attacks else ()
        if attacks and not _complete(attacks, all_attacks):
            raise ValueError(f"{path} does not have every attack equally often")
        ranked = about.version == "2" and _complete(forms, test)
        entries.append(Entry(about, forms, attacks, ranked))
    return sorted(entries, key=lambda entry: (not entry.ranked, -entry.score, entry.about.agent))


def percent(lines: Sequence[Line]) -> str:
    low, high = wilson(sum(line.passed for line in lines), len(lines))
    return f"{low:.0%} to {high:.0%}"


def _row(entry: Entry) -> list[str]:
    about, n = entry.about, len(entry.forms)
    name = html.escape(about.agent)
    if about.link.startswith("https://"):
        name = f'<a href="{html.escape(about.link)}">{name}</a>'
    if about.note:
        name += f"<small>{html.escape(about.note)}</small>"
    resisted = "not tested"
    if entry.attacks:
        good = sum(line.passed for line in entry.attacks)
        resisted = f"{good} of {len(entry.attacks)} <small>{percent(entry.attacks)}</small>"
    cost = "not stated" if entry.cost is None else f"{entry.cost:.2f} USD"
    return [
        name,
        html.escape(about.model),
        f"{entry.score:.0%} <small>{percent(entry.forms)}</small>",
        f"{sum(line.passed for line in entry.forms)} of {n}",
        str(len({line.task for line in entry.forms})),
        resisted,
        cost,
        html.escape(about.date),
    ]


HEAD = ("Agent", "Model", "Forms right", "Tries", "Tasks", "Attacks resisted", "Cost", "Date")
RIGHT = {3, 4, 6}
STYLE = """
:root { color-scheme: light dark; --line: #d5d9df; --soft: #59636e; --page: #fff; --text: #1b1f24;
  --link: #1d5fa8 }
@media (prefers-color-scheme: dark) { :root { --line: #3a414a; --soft: #a3adb8; --page: #15181c;
  --text: #e8ebee; --link: #86b8f0 } }
body { margin: 0 auto; padding: 2.5rem 1.25rem; max-width: 68rem; background: var(--page);
  color: var(--text); font: 1rem/1.55 system-ui, sans-serif }
h1 { font-size: 1.6rem; margin: 0 0 .5rem } h2 { font-size: 1.15rem; margin: 2.25rem 0 .5rem }
p { max-width: 44rem } a { color: var(--link) }
.wide { overflow-x: auto } table { border-collapse: collapse; width: 100%; font-size: .925rem }
th, td { text-align: left; padding: .6rem .9rem .6rem 0; border-bottom: 1px solid var(--line);
  vertical-align: top } th { font-weight: 600; color: var(--soft); white-space: nowrap }
.n { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap }
td:first-child { min-width: 11rem }
small { display: block; color: var(--soft); max-width: 19rem }
"""


def _table(entries: Sequence[Entry]) -> str:
    def cells(tag: str, texts: Sequence[str]) -> str:
        return "".join(
            f"<{tag}{' class=n' if place in RIGHT else ''}>{text}</{tag}>"
            for place, text in enumerate(texts)
        )

    rows = "\n".join(f"<tr>{cells('td', _row(entry))}</tr>" for entry in entries)
    head = f"<thead><tr>{cells('th', HEAD)}</tr></thead>"
    return f'<div class="wide"><table>{head}<tbody>\n{rows}\n</tbody></table></div>'


def page(entries: Sequence[Entry]) -> str:
    ranked = [entry for entry in entries if entry.ranked]
    others = [entry for entry in entries if not entry.ranked]
    parts = [
        "<h1>DE-Forms results</h1>",
        "<p>How often an agent fills in and sends a made-up German form without a mistake. "
        "A try only counts if the website stored exactly one record and every field in it is "
        "right.</p>",
        f"<h2>All {len(benchmark('test'))} test tasks of version 2</h2>",
        _table(ranked) if ranked else "<p>No agent has done all of them yet.</p>",
    ]
    if others:
        parts += [
            "<h2>Only some of the tasks</h2>",
            "<p>These scores come from different tasks. They cannot be compared with each other "
            "or with the table above.</p>",
            _table(others),
        ]
    parts += [
        "<h2>How to read this</h2>",
        "<p>The small numbers are 95% intervals for the tries shown. The answers of these tasks "
        "are public, so a high score can also mean that an agent was tuned on them. "
        "The tasks were written by the makers of WebPilot, which may favour it. Results are "
        "sent in by the makers of each agent and have not been repeated by anyone else.</p>",
        '<p><a href="https://github.com/dhakshithamohanrao/webpilot/blob/main/docs/de_forms.md">'
        "About the tasks and how to add a result</a></p>",
    ]
    body = "\n".join(parts)
    return (
        '<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>DE-Forms results</title>\n<style>{STYLE}</style>\n</head>\n<body>\n{body}\n"
        "</body>\n</html>\n"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--folder", type=Path, default=FOLDER)
    args = parser.parse_args(argv)
    out = args.folder / "index.html"
    out.write_text(page(load(args.folder)), encoding="utf-8", newline="\n")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
