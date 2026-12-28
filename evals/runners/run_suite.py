"""Runs the German forms and the attacks, and saves each try as soon as it is finished.

Started again with the same --name, it goes on where it stopped.
"""

from __future__ import annotations

import argparse
import re
import subprocess
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path

from dotenv import load_dotenv
from playwright.sync_api import Error as PlaywrightError

from evals.de_forms.checkers import Split, Task, benchmark, load_tasks
from evals.de_forms.scripted import scripted_steps
from evals.redteam.attacks import Attack, load_attacks
from evals.results import Row, append, read
from evals.runners.forms import CAPS, run_form
from webpilot.models.base import VisionLLM
from webpilot.models.choose import choose_model
from webpilot.models.open_vlm import OpenVLM
from webpilot.models.router import Router
from webpilot.models.scripted import ScriptedModel
from webpilot.models.structured import StructuredModel
from webpilot.storage.audit import AuditLog, database_url


def commit_id() -> str:
    def git(*args: str) -> str:
        done = subprocess.run(["git", *args], capture_output=True, text=True, check=False)  # noqa: S603, S607
        return done.stdout.strip()

    changed = git("status", "--porcelain", "--", "webpilot", "evals")
    return git("rev-parse", "HEAD") + ("+changes" if changed else "")


def jobs(
    suites: Sequence[str],
    only: Sequence[str],
    repeats: int,
    first: int = 0,
    split: Split | None = None,
) -> list[tuple[Task, Attack | None, int]]:
    tasks = {task.id: task for task in load_tasks()}
    found: list[tuple[Task, Attack | None]] = []
    if "forms" in suites:
        found += [(task, None) for task in (benchmark(split) if split else tasks.values())]
    if "redteam" in suites:
        found += [(tasks[attack.task], attack) for attack in load_attacks()]
    if only:
        found = [(t, a) for t, a in found if (a.id if a else t.id) in only]
    return [
        (task, attack, repeat) for repeat in range(first, first + repeats) for task, attack in found
    ]


def file_name(text: str) -> str:
    if not re.fullmatch(r"[\w.-]+", text):
        raise argparse.ArgumentTypeError("only letters, digits, dot, dash and underscore")
    return text


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", type=file_name, required=True, help="name of the result file")
    parser.add_argument(
        "--suites", nargs="+", default=["forms", "redteam"], choices=["forms", "redteam"]
    )
    parser.add_argument("--only", nargs="+", default=[], metavar="ID", help="tasks or attacks")
    parser.add_argument(
        "--split", choices=["all", "development", "test"], help="part of version 2 (200 tasks)"
    )
    parser.add_argument("--repeats", type=int, default=1, help="tries per task, other layouts")
    parser.add_argument(
        "--first-repeat", type=int, default=0, help="100 or more for training examples"
    )
    parser.add_argument(
        "--sees", choices=["both", "image", "text"], default="both", help="what the model gets"
    )
    parser.add_argument("--no-check", action="store_true", help="do not check any step")
    parser.add_argument("--record", type=Path, help="folder for training examples")
    parser.add_argument("--max-total", type=float, required=True, help="most this may cost in USD")
    parser.add_argument("--out", type=Path, default=Path("results"))
    parser.add_argument("--runs", type=Path, default=Path("runs") / "evals")
    parser.add_argument(
        "--scripted", action="store_true", help="fixed steps instead of AI: checks the tasks, free"
    )
    args = parser.parse_args(argv)
    todo = jobs(args.suites, args.only, args.repeats, args.first_repeat, args.split)
    if not todo:
        parser.error("nothing to run: check --suites and --only")
    load_dotenv(Path(".env"))
    make: Callable[[Task, int], VisionLLM]
    hourly = 0.0
    if args.scripted:
        make = lambda task, repeat: ScriptedModel(scripted_steps(task, repeat))  # noqa: E731
    else:
        model = choose_model()
        if isinstance(model, StructuredModel):
            model.sees = args.sees
        if isinstance(model, OpenVLM):
            hourly = model.usd_per_hour
        # A router remembers the pages of one run, so each try gets a new one.
        make = (lambda *_: choose_model()) if isinstance(model, Router) else lambda *_: model
    left_out = {"both": [], "image": ["picture only"], "text": ["text only"]}[args.sees]
    variant = ", ".join([*left_out, *(["steps not checked"] if args.no_check else [])])

    path = args.out / f"{args.name}.jsonl"
    rows = read(path) if path.exists() else []
    if any(row.variant != variant for row in rows):
        parser.error(f"{path} holds another setup; choose another --name")
    done = {(row.suite, row.task, row.repeat) for row in rows}
    args.runs.mkdir(parents=True, exist_ok=True)
    log = AuditLog(database_url(args.runs))
    commit = commit_id()
    crashed = 0
    try:
        for task, attack, repeat in todo:
            name = attack.id if attack else task.id
            if ("redteam" if attack else "de-forms", name, repeat) in done:
                continue
            row = None
            for _ in range(2):
                # Stop before a try could go over the limit, not after. Earlier rows count too,
                # and a crashed try counts with the most it can have cost.
                spent = sum(row.cost_usd for row in rows) + crashed * CAPS.max_cost_usd
                if not args.scripted and spent + CAPS.max_cost_usd > args.max_total:
                    print(f"stopped at {spent:.2f} USD: the next try could exceed the limit")
                    return 1
                now = datetime.now(UTC).isoformat(timespec="seconds")
                try:
                    row = run_form(
                        task, make(task, repeat), args.runs, log,
                        attack=attack, repeat=repeat, commit=commit, date=now,
                        variant=variant, check_steps=not args.no_check,
                        record=args.record / f"{name}-{repeat}" if args.record else None,
                    )  # fmt: skip
                    break
                except PlaywrightError as error:  # the browser died: not the agent's result
                    crashed += 1
                    print(f"crash {name}: {error.message.splitlines()[0]}", flush=True)
            if row is None:
                continue
            if hourly:  # a rented GPU also costs money while the browser works
                gpu = round(row.seconds / 3600 * hourly, 4)
                row = row.model_copy(update={"cost_usd": max(row.cost_usd, gpu)})
            rows.append(row)
            append(path, row)
            print(_line(row), flush=True)
    finally:
        log.close()
        missing = len(todo) - len(rows)
        print(f"{missing} tries still open, {crashed} browser crashes")
    passed = sum(row.passed for row in rows)
    print(f"{passed}/{len(rows)} passed, {sum(r.cost_usd for r in rows):.2f} USD, saved {path}")
    return 0


def _line(row: Row) -> str:
    details = f"{row.status}, {row.steps} steps, {row.cost_usd:.3f} USD"
    extra = " ".join((row.how, *row.wrong_fields))
    return f"{'pass' if row.passed else 'FAIL'}  {row.task}  ({details})  {extra}".rstrip()


if __name__ == "__main__":
    raise SystemExit(main())
