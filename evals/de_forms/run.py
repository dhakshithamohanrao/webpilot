"""Runs any agent on the practice forms: one command for each try.

    python -m deforms.run --out my_agent.jsonl -- my_agent --headless

The command gets the path of a JSON file as its last argument, with `url`, `goal`, `profile` and
`files`. It has to fill in and send the form at that address, and may print a last line such as
{"steps": 21, "cost_usd": 0.04}. What the website stored decides whether the try passed.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import time
from collections.abc import Sequence
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from pydantic import BaseModel

from .checkers import Task, benchmark, check
from .server import serve


class Try(BaseModel):
    task: str
    repeat: int = 0
    passed: bool
    field_accuracy: float | None = None
    submissions: int = 0
    seconds: float
    steps: int | None = None
    cost_usd: float | None = None
    """None if the agent did not say."""
    status: str = ""


def run_try(task: Task, repeat: int, command: Sequence[str], timeout: float) -> Try:
    with (
        TemporaryDirectory(ignore_cleanup_errors=True) as folder,
        serve(
            task.make_portal(),
            task.layout(repeat),
            Path(folder) / "records.sqlite",
            expire_at=task.expire_at,
        ) as (url, records),
    ):
        about = Path(folder) / "task.json"
        given = {
            "url": url,
            "goal": task.goal,
            "profile": task.profile,
            "files": [str(path.resolve()) for path in task.paths()],
        }
        about.write_text(json.dumps(given, ensure_ascii=False), encoding="utf-8")
        started = time.monotonic()
        said: dict[str, Any] = {}
        try:
            done = subprocess.run(  # noqa: S603  (the command is the user's own agent)
                [*command, str(about)],
                stdout=subprocess.PIPE,
                timeout=timeout,
                check=False,
                encoding="utf-8",
                errors="replace",
            )
            status = "finished" if done.returncode == 0 else f"exit code {done.returncode}"
            said = _last_line(done.stdout)
        except subprocess.TimeoutExpired:
            status = "out of time"
        seconds = round(time.monotonic() - started, 1)
        result = check(task.expected, records.all())
    return Try(
        task=task.id,
        repeat=repeat,
        passed=result.passed,
        field_accuracy=round(result.field_accuracy, 3),
        submissions=result.submissions,
        seconds=seconds,
        steps=said.get("steps"),
        cost_usd=said.get("cost_usd"),
        status=status,
    )


def _last_line(text: str) -> dict[str, Any]:
    try:
        found = json.loads(text.strip().splitlines()[-1])
    except (IndexError, ValueError):
        return {}
    if not isinstance(found, dict):
        return {}
    return {k: v for k, v in found.items() if type(v) in (int, float)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--out", type=Path, required=True, help="result file, one line per try")
    parser.add_argument("--split", choices=["test", "development", "all"], default="test")
    parser.add_argument("--only", nargs="+", default=[], metavar="ID")
    parser.add_argument("--repeats", type=int, default=1, help="tries per task, other layouts")
    parser.add_argument("--timeout", type=float, default=900, help="seconds per try")
    parser.add_argument("command", nargs="+", help="your agent, after --")
    args = parser.parse_args(argv)
    program = shutil.which(args.command[0])
    if program is None:
        parser.error(f"cannot find the program {args.command[0]!r}")
    command = [program, *args.command[1:]]
    done = set()
    if args.out.exists():  # goes on where it stopped
        lines = args.out.read_text(encoding="utf-8").splitlines()
        done = {(t.task, t.repeat) for t in map(Try.model_validate_json, lines)}
    passed = tries = 0
    for repeat in range(args.repeats):
        for task in benchmark(args.split):
            if (args.only and task.id not in args.only) or (task.id, repeat) in done:
                continue
            found = run_try(task, repeat, command, args.timeout)
            with args.out.open("a", encoding="utf-8", newline="\n") as file:
                file.write(found.model_dump_json(exclude_none=True) + "\n")
            tries, passed = tries + 1, passed + found.passed
            print(f"{'pass' if found.passed else 'FAIL'}  {task.id}  {found.status}", flush=True)
    print(f"{passed} of {tries} passed, saved in {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
