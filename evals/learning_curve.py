"""Does the agent get better with experience? Learns on one half of the forms, tests on the other.

Round 0 tests with an empty memory. Each further round works on the training forms, remembers what
it learned and tests again. The test forms are never learned from. Started again with the same
--name, it goes on where it stopped.
"""

from __future__ import annotations

import argparse
import html
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import get_args

from dotenv import load_dotenv
from playwright.sync_api import Error as PlaywrightError

from evals.beginner import Beginner
from evals.compare import rate
from evals.de_forms.checkers import Task, load_tasks
from evals.results import Row, append, read
from evals.runners.forms import CAPS, Reflect, run_form
from evals.runners.run_suite import commit_id, file_name
from evals.stats import paired_bootstrap, wilson
from webpilot.memory.experience import Memory, Use
from webpilot.models.base import VisionLLM
from webpilot.models.choose import choose_model
from webpilot.models.structured import StructuredModel
from webpilot.storage.audit import AuditLog, database_url


def split(tasks: Sequence[Task], per_level: int = 2) -> tuple[list[Task], list[Task]]:
    """Training and test forms, with the same number for each website and level."""
    groups: dict[tuple[str, str], list[Task]] = {}
    for task in sorted(tasks, key=lambda task: task.id):
        groups.setdefault((task.portal, task.difficulty), []).append(task)
    train = [task for group in groups.values() for task in group[:2][:per_level]]
    test = [task for group in groups.values() for task in group[2:][:per_level]]
    return train, test


def plan(
    train: Sequence[Task], test: Sequence[Task], rounds: int
) -> list[tuple[int, bool, Task, int]]:
    """(round, learns, task, repeat). Training uses other layouts than the test, which always
    looks the same, so that rounds can be compared task by task."""
    todo = [(0, False, task, 0) for task in test]
    for number in range(1, rounds + 1):
        todo += [(number, True, task, number) for task in train]
        todo += [(number, False, task, 0) for task in test]
    return todo


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", type=file_name, required=True, help="name of the result file")
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--use", choices=get_args(Use), default="both")
    parser.add_argument(
        "--per-level", type=int, choices=[1, 2], default=2, help="forms per website and level"
    )
    parser.add_argument("--max-total", type=float, required=True, help="most this may cost in USD")
    parser.add_argument("--out", type=Path, default=Path("results") / "learning")
    parser.add_argument("--runs", type=Path, default=Path("runs") / "learning")
    parser.add_argument("--only", nargs="+", default=[], metavar="ID", help="only these forms")
    parser.add_argument(
        "--beginner", action="store_true", help="a stand-in without AI: tries the memory, free"
    )
    args = parser.parse_args(argv)
    train, test = (
        [task for task in half if not args.only or task.id in args.only]
        for half in split(load_tasks(), args.per_level)
    )
    if not test:
        parser.error("no test forms: check --only")
    load_dotenv(Path(".env"))
    make: Callable[[Task, int], VisionLLM] = Beginner
    reflect: Reflect | None = None
    if not args.beginner:
        model = choose_model()
        make = lambda *_: model  # noqa: E731
        if isinstance(model, StructuredModel):
            reflect = partial(model.reflect, timeout_s=60)

    path = args.out / f"{args.name}.jsonl"
    folder = args.runs / args.name
    folder.mkdir(parents=True, exist_ok=True)
    current = folder / "memory.json"
    rows = read(path) if path.exists() else []
    if any(row.variant != args.use for row in rows):
        parser.error(f"{path} was made with another --use; choose another --name")
    done = {(row.round, row.split, row.task) for row in rows}
    memory = Memory.load(current) if rows else Memory()
    forbidden = {task.id for task in test}
    log = AuditLog(database_url(folder))
    commit = commit_id()
    lost = 0
    try:
        for number, learns, task, repeat in plan(train, test, args.rounds):
            half = "train" if learns else "test"
            if (number, half, task.id) in done:
                continue
            if (learns and task.id in forbidden) or memory.sources & forbidden:
                raise RuntimeError("a test form got into the memory; this result is worthless")
            row = None
            for _ in range(2):
                spent = sum(row.cost_usd for row in rows) + lost * CAPS.max_cost_usd
                if not args.beginner and spent + CAPS.max_cost_usd > args.max_total:
                    print(f"stopped at {spent:.2f} USD: the next try could exceed the limit")
                    return 1
                try:
                    row = run_form(
                        task, make(task, repeat), folder, log, repeat=repeat, commit=commit,
                        date=datetime.now(UTC).isoformat(timespec="seconds"), variant=args.use,
                        memory=memory, use=args.use, learn=learns, reflect=reflect,
                    )  # fmt: skip
                    break
                except PlaywrightError as error:
                    lost += 1
                    print(f"crash {task.id}: {error.message.splitlines()[0]}", flush=True)
            if row is None:
                print("stopped: a later round would not be comparable without this form")
                return 1
            if learns:
                memory.save(current)
                memory.save(folder / f"memory_round_{number}.json")
            row = row.model_copy(update={"round": number, "split": half})
            rows.append(row)
            append(path, row)
            print(
                f"round {number} {half:5} {'pass' if row.passed else 'FAIL'} {task.id}: "
                f"{row.decisions} decisions, {row.steps} steps, {row.cost_usd:.3f} USD",
                flush=True,
            )
    finally:
        log.close()
    page, chart = report(rows)
    (folder / "learning.md").write_text(page, encoding="utf-8", newline="\n")
    (folder / "learning.svg").write_text(chart, encoding="utf-8", newline="\n")
    print(f"\n{page}\nsaved {folder / 'learning.md'} and {path}")
    return 0


def report(rows: Sequence[Row]) -> tuple[str, str]:
    """A table with one line per round, and the chart."""
    rounds: dict[int, dict[str, Row]] = {}
    for row in rows:
        if row.split == "test":
            rounds.setdefault(row.round, {})[row.task] = row
    shared = set.intersection(*(set(tries) for tries in rounds.values()))
    tries = {n: [rounds[n][task] for task in sorted(shared)] for n in sorted(rounds)}
    out = [
        f"Model: {rows[0].model}. Memory: {rows[0].variant}. "
        f"{len(shared)} test forms that were never learned from.",
        "",
        "| Round | Passed | Decisions per form | Steps per form | Cost per form |",
        "|---|---|---|---|---|",
    ]
    for number, mine in tries.items():
        n = len(mine)
        out.append(
            f"| {number} | {rate(mine)} | {sum(r.decisions for r in mine) / n:.1f} "
            f"| {sum(r.steps for r in mine) / n:.1f} "
            f"| {sum(r.cost_usd for r in mine) / n:.3f} USD |"
        )
    first, last = tries[min(tries)], tries[max(tries)]
    if first is not last:
        out += ["", f"From round {min(tries)} to {max(tries)}, form by form:", ""]
        gain = paired_bootstrap([r.passed for r in first], [r.passed for r in last])
        fewer = paired_bootstrap([r.decisions for r in first], [r.decisions for r in last])
        out += [
            "- passed: {:+.0%} (95% interval {:+.0%} to {:+.0%})".format(*gain),
            "- decisions: {:+.1f} (95% interval {:+.1f} to {:+.1f})".format(*fewer),
        ]
    return "\n".join(out) + "\n", _chart(tries, rows[0].model)


def _chart(tries: dict[int, list[Row]], model: str) -> str:
    """Two small charts side by side, because the two numbers have different units."""
    success = []
    for mine in tries.values():
        passed = sum(row.passed for row in mine)
        low, high = wilson(passed, len(mine))
        success.append((passed / len(mine), low, high))
    effort = []
    for mine in tries.values():
        values = [float(row.decisions) for row in mine]
        mean, low, high = paired_bootstrap([0.0] * len(values), values)
        effort.append((mean, low, high))
    top = max(high for *_, high in effort) * 1.1
    names = [str(number) for number in tries]
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 720 270" role="img" '
        'font-family="system-ui, sans-serif" font-size="13" fill="#1f2937">',
        f"<title>Learning curve of {html.escape(model)}</title>",
        '<rect width="720" height="270" fill="#ffffff"/>',
        *_panel(50, "Forms passed", names, success, 1.0, lambda v: f"{v:.0%}"),
        *_panel(410, "Decisions per form", names, effort, top, lambda v: f"{v:.0f}"),
        '<text x="360" y="262" text-anchor="middle" fill="#4b5563">'
        "Learning round, bars show 95% intervals</text>",
    ]
    return "\n".join([*parts, "</svg>"]) + "\n"


def _panel(
    left: int,
    title: str,
    names: Sequence[str],
    points: Sequence[tuple[float, float, float]],
    top: float,
    show: Callable[[float], str],
) -> list[str]:
    def y(value: float) -> float:
        return 210 - 160 * value / top

    parts = [f'<text x="{left}" y="24" font-weight="600">{title}</text>']
    for share in (0.0, 0.5, 1.0):
        height = y(top * share)
        parts += [
            f'<path d="M{left} {height:.1f}h270" stroke="#e5e7eb"/>',
            f'<text x="{left - 8}" y="{height + 4:.1f}" text-anchor="end" fill="#4b5563">'
            f"{show(top * share)}</text>",
        ]
    xs = [left + 30 + 210 * i / max(len(points) - 1, 1) for i in range(len(points))]
    line = " ".join(f"{x:.1f},{y(p[0]):.1f}" for x, p in zip(xs, points, strict=True))
    parts.append(f'<polyline points="{line}" fill="none" stroke="#2563a8" stroke-width="2"/>')
    for x, name, (mean, low, high) in zip(xs, names, points, strict=True):
        parts += [
            f'<path d="M{x:.1f} {y(low):.1f}V{y(high):.1f}" stroke="#93b4d8" stroke-width="2"/>',
            f'<circle cx="{x:.1f}" cy="{y(mean):.1f}" r="4" fill="#2563a8"/>',
            f'<text x="{x + 8:.1f}" y="{y(mean) - 8:.1f}">{show(mean)}</text>',
            f'<text x="{x:.1f}" y="232" text-anchor="middle">{name}</text>',
        ]
    return parts


if __name__ == "__main__":
    raise SystemExit(main())
