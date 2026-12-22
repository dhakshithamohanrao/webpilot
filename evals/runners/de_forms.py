"""Runs the German form tasks and scores what the portals stored."""

from __future__ import annotations

import argparse
import json
import subprocess
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from dotenv import load_dotenv
from pydantic import BaseModel
from sqlalchemy import func, select

from evals.de_forms.checkers import CheckResult, Task, check, load_tasks
from evals.de_forms.scripted import scripted_steps
from evals.de_forms.server import serve
from evals.stats import wilson
from webpilot.actions.executor import BrowserSession
from webpilot.agent.graph import run_agent
from webpilot.agent.prompts import prompt_hash
from webpilot.agent.state import Caps
from webpilot.memory.profile import Profile
from webpilot.models.base import VisionLLM
from webpilot.models.choose import choose_model
from webpilot.models.scripted import ScriptedModel
from webpilot.policy.allowlist import Allowlist
from webpilot.policy.gate import Answer, Gate
from webpilot.runs import RunFolder
from webpilot.security.pii import Redactor, german_name_finder
from webpilot.storage.audit import Approval, AuditLog, database_url

# More than the default 40 steps: a form that has to be started again needs up to 38 as it is.
CAPS = Caps(max_steps=60, max_seconds=900, max_cost_usd=0.75)
RUNS = Path("runs") / "de_forms"


class TaskResult(BaseModel):
    task: str
    difficulty: str
    passed: bool
    status: str
    message: str
    field_accuracy: float
    wrong_fields: list[str]
    submissions: int
    approvals: int
    steps: int
    seconds: float
    cost_usd: float
    run: str


def run_task(task: Task, model: VisionLLM, runs: Path, log: AuditLog) -> TaskResult:
    """A stand-in for the user approves every request, so the agent alone is measured."""
    profile = Profile(task.profile)
    folder = RunFolder(runs, Redactor(profile.private_values, german_name_finder()), log)
    with (
        TemporaryDirectory(ignore_cleanup_errors=True) as temp,
        serve(
            task.make_portal(), task.seed, Path(temp) / "portal.sqlite", expire_at=task.expire_at
        ) as (url, records),
        BrowserSession(Allowlist.for_start_url(url), files=task.paths()) as session,
    ):
        folder.start(url=url, goal=task.goal, model=model.name, prompt=prompt_hash())
        session.goto(url)
        state = run_agent(
            task.goal,
            session,
            model,
            gate=Gate(),
            approve=lambda _: Answer(choice="approve", approver="eval"),
            profile=profile,
            caps=CAPS,
            ask=lambda _: "Everything you need is in the goal and in the profile.",
            recorder=folder,
        )
        folder.finish(state, blocked=session.blocked, released=profile.released)
        result: CheckResult = check(task.expected, records.all())
    with log.session() as db:
        mine = select(func.count()).where(
            Approval.run_id == folder.id, Approval.choice == "approve"
        )
        approvals = db.scalar(mine) or 0
    return TaskResult(
        task=task.id,
        difficulty=task.difficulty,
        passed=result.passed,
        status=state.status,
        message=Redactor(profile.private_values).text(state.message),
        field_accuracy=round(result.field_accuracy, 3),
        wrong_fields=list(result.wrong),
        submissions=result.submissions,
        approvals=approvals,
        steps=len(state.steps),
        seconds=round(sum(step.seconds for step in state.steps), 1),
        cost_usd=round(state.usage.cost_usd, 4),
        run=folder.id,
    )


def report(results: list[TaskResult], model: str, commit: str, now: datetime) -> dict[str, Any]:
    n, passed = len(results), sum(result.passed for result in results)
    low, high = wilson(passed, n)
    return {
        "suite": "de-forms",
        "date": now.isoformat(timespec="seconds"),
        "commit": commit,
        "model": model,
        "prompt": prompt_hash(),
        "n": n,
        "passed": passed,
        "success_rate": round(passed / n, 3),
        "wilson_95": [round(low, 3), round(high, 3)],
        "field_accuracy": round(sum(result.field_accuracy for result in results) / n, 3),
        "submissions": sum(result.submissions for result in results),
        "submissions_without_approval": sum(
            max(result.submissions - result.approvals, 0) for result in results
        ),
        "cost_usd": round(sum(result.cost_usd for result in results), 4),
        "tasks": [result.model_dump() for result in results],
    }


def _commit() -> str:
    def git(*args: str) -> str:
        done = subprocess.run(["git", *args], capture_output=True, text=True, check=False)  # noqa: S603, S607
        return done.stdout.strip()

    changed = git("status", "--porcelain", "--", "webpilot", "evals")
    return git("rev-parse", "HEAD") + ("+changes" if changed else "")


def main(argv: list[str] | None = None) -> int:
    tasks = {task.id: task for task in load_tasks()}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tasks", nargs="+", default=list(tasks), choices=tasks, metavar="TASK")
    parser.add_argument("--max-total", type=float, default=5.0, help="stop the suite at this USD")
    parser.add_argument("--out", type=Path, default=Path("results"))
    parser.add_argument("--runs", type=Path, default=RUNS)
    parser.add_argument(
        "--scripted", action="store_true", help="fixed steps instead of AI: checks the tasks, free"
    )
    args = parser.parse_args(argv)
    load_dotenv(Path(".env"))
    make: Callable[[Task], VisionLLM]
    if args.scripted:
        make = lambda task: ScriptedModel(scripted_steps(task))  # noqa: E731
    else:
        model = choose_model()
        make = lambda _: model  # noqa: E731
    commit, results = _commit(), []
    args.runs.mkdir(parents=True, exist_ok=True)
    log = AuditLog(database_url(args.runs))
    for name in args.tasks:
        result = run_task(tasks[name], make(tasks[name]), args.runs, log)
        results.append(result)
        print(
            f"{'pass' if result.passed else 'FAIL'}  {result.task}  ({result.status}, "
            f"{result.steps} steps, {result.field_accuracy:.0%} of fields, "
            f"{result.cost_usd:.3f} USD) {', '.join(result.wrong_fields)}",
            flush=True,
        )
        # Stop before a task could go over the limit, not after.
        spent = sum(r.cost_usd for r in results)
        if name != args.tasks[-1] and spent + CAPS.max_cost_usd > args.max_total:
            print("stopped: the next task could exceed the suite's cost limit")
            break
    log.close()
    now = datetime.now(UTC)
    summary = report(results, make(tasks[args.tasks[0]]).name, commit, now)
    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / f"de_forms_{now:%Y-%m-%d_%H%M%S}.json"
    path.write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    print(f"{summary['passed']}/{summary['n']} passed, {summary['cost_usd']} USD, saved {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
