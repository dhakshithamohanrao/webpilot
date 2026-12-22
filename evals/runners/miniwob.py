"""Runs the 20-task MiniWoB++ smoke test through BrowserGym.

BrowserGym pins an old Playwright, so this runs in its own environment. See docs/evals.md.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from pydantic import BaseModel

from evals.stats import wilson
from webpilot.actions.executor import BrowserSession
from webpilot.agent.graph import run_agent
from webpilot.agent.prompts import prompt_hash
from webpilot.agent.state import Caps
from webpilot.models.base import VisionLLM
from webpilot.models.choose import choose_model
from webpilot.policy.allowlist import Allowlist

TASKS = (
    "click-test", "click-button", "click-checkboxes", "click-dialog", "click-link",
    "click-option", "click-tab", "click-collapsible", "enter-text", "enter-password",
    "enter-date", "enter-time", "focus-text", "login-user", "choose-list",
    "choose-date", "search-engine", "navigate-tree", "read-table", "use-autocomplete",
)  # fmt: skip
CAPS = Caps(max_steps=15, max_seconds=180, max_cost_usd=0.25)


class TaskResult(BaseModel):
    task: str
    seed: int
    success: bool
    status: str
    message: str
    steps: int
    seconds: float
    cost_usd: float


def run_task(task: str, seed: int, model: VisionLLM, html: Path) -> TaskResult:
    """Success is MiniWoB's own reward, never the agent's claim."""
    import browsergym.miniwob  # noqa: F401  (registers the tasks)
    import gymnasium

    os.environ["MINIWOB_URL"] = (html / "miniwob").as_uri() + "/"
    env: Any = gymnasium.make(f"browsergym/miniwob.{task}")
    try:
        env.reset(seed=seed)
        inner = env.unwrapped
        allowlist = Allowlist.for_start_url(inner.page.url, file_root=html)
        with BrowserSession(allowlist, page=inner.page) as session:
            state = run_agent(
                inner.goal_object[0]["text"],
                session,
                model,
                caps=CAPS,
                stop_when=lambda: bool(inner.page.evaluate("WOB_DONE_GLOBAL")),
            )
            reward = inner.task.validate(inner.page, [])[0]
    finally:
        env.close()
    return TaskResult(
        task=task,
        seed=seed,
        success=reward > 0,
        status=state.status,
        message=state.message,
        steps=len(state.steps),
        seconds=round(sum(step.seconds for step in state.steps), 1),
        cost_usd=state.usage.cost_usd,
    )


def report(results: list[TaskResult], model: str, now: datetime) -> dict[str, Any]:
    passed = sum(result.success for result in results)
    low, high = wilson(passed, len(results))
    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"],  # noqa: S607
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    return {
        "suite": "miniwob-smoke",
        "date": now.isoformat(timespec="seconds"),
        "commit": commit,
        "model": model,
        "prompt": prompt_hash(),
        "n": len(results),
        "passed": passed,
        "success_rate": passed / len(results),
        "wilson_95": [round(low, 3), round(high, 3)],
        "cost_usd": round(sum(result.cost_usd for result in results), 4),
        "tasks": [result.model_dump() for result in results],
    }


def main(make_model: Callable[[], VisionLLM] = choose_model) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--html", type=Path, required=True, help="miniwob-plusplus/miniwob/html")
    parser.add_argument("--out", type=Path, default=Path("results"))
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--tasks", nargs="+", default=TASKS, choices=TASKS, metavar="TASK")
    args = parser.parse_args()
    load_dotenv(Path(".env"))
    model = make_model()
    results = []
    for task in args.tasks:
        result = run_task(task, args.seed, model, args.html.resolve())
        results.append(result)
        print(f"{'pass' if result.success else 'FAIL'}  {task}  ({result.status})", flush=True)
    now = datetime.now(UTC)
    summary = report(results, model.name, now)
    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / f"miniwob_{now:%Y-%m-%d_%H%M%S}.json"
    path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"{summary['passed']}/{summary['n']} passed, {summary['cost_usd']} USD, saved {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
