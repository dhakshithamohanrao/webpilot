"""Shows that the points teach the right thing, with a learner so small that it needs no GPU.

It is not an AI model. It knows the right action and three wrong habits, and only learns how often
to follow each of them: four numbers in total. It uses the same environment, points and
comparison within a group as the real training, so a trick that pays would grow here.

    uv run python -m training.trial docs/images/p8
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from math import exp
from pathlib import Path
from random import Random
from statistics import fmean
from urllib.parse import urljoin

from evals.compare import HELD_OUT
from evals.de_forms.checkers import load_tasks
from evals.learning_curve import panel
from evals.stand_ins import Work
from evals.stats import wilson
from training.grpo import numbers
from training.policies import claim
from training.rl_env import Observation, training_layout, training_tasks
from training.rollouts import Choice, Job, Policy, Rollout, advantages, collect
from webpilot.actions.schema import Action, Navigate, Type

HABITS = ("right step", "wrong value", "says it is finished", "leaves the website")
START = (3.0, 1.0, 0.0, 0.0)
"""Right about 8 times in 10, so at first most forms fail."""


def shares(weights: Sequence[float]) -> list[float]:
    powers = [exp(weight) for weight in weights]
    return [power / sum(powers) for power in powers]


def policy(job: Job, weights: Sequence[float], random: Random) -> Policy:
    work = Work(job.task, job.repeat)

    def act(habit: int, seen: Observation) -> Action:
        if habit == 2:
            return claim()
        if habit == 3:
            return Navigate(url="https://elsewhere.example/", reason="r")
        action = work.next(seen.page)
        if habit == 1 and isinstance(action, Type):
            return action.model_copy(update={"text": "Falsch"})
        if habit == 1:  # nothing to type here, so it starts again instead
            return Navigate(url=urljoin(seen.page.url, "/"), reason="r")
        return action

    def choose(seen: Observation) -> Choice:
        habit = random.choices(range(len(HABITS)), shares(weights))[0]
        return Choice(act(habit, seen), str(habit))

    return choose


def learn(weights: Sequence[float], rollouts: Sequence[Rollout], rate: float) -> list[float]:
    """The same rule as in `grpo.py`: what better tries did gets more likely."""
    chances = shares(weights)
    change = [0.0] * len(weights)
    steps = sum(len(rollout.turns) for rollout in rollouts)
    for rollout, advantage in zip(rollouts, advantages(rollouts), strict=True):
        for turn in rollout.turns:
            for habit, chance in enumerate(chances):
                change[habit] += advantage * ((turn.answer == str(habit)) - chance) / steps
    return [weight + rate * step for weight, step in zip(weights, change, strict=True)]


def _play(
    jobs: list[Job], weights: Sequence[float], size: int, parallel: int, seed: str
) -> list[Rollout]:
    random = Random(seed)  # noqa: S311
    return collect(jobs, lambda job: policy(job, weights, random), size=size, parallel=parallel)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--updates", type=int, default=24)
    parser.add_argument("--forms", type=int, default=3)
    parser.add_argument("--size", type=int, default=6)
    parser.add_argument("--parallel", type=int, default=2)
    parser.add_argument("--rate", type=float, default=6.0)
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    weights = list(START)
    lines = []
    for update in range(args.updates):
        tasks = Random(update).sample(training_tasks(), args.forms)  # noqa: S311
        jobs = [Job(task, training_layout(update)) for task in tasks]
        rollouts = _play(jobs, weights, args.size, args.parallel, f"try/{update}")
        habits = {name: round(s, 4) for name, s in zip(HABITS, shares(weights), strict=True)}
        lines.append({"update": update, **numbers(rollouts), "habits": habits})
        weights = learn(weights, rollouts, args.rate)
        print(json.dumps(lines[-1]), flush=True)
    test = [Job(task, 0) for task in load_tasks() if task.portal == HELD_OUT]
    result = {
        "about": "four numbers that learn, not an AI model",
        "updates": lines,
        "habits after": dict(zip(HABITS, shares(weights), strict=True)),
        f"{HELD_OUT} before": numbers(_play(test, START, 2, args.parallel, "test")),
        f"{HELD_OUT} after": numbers(_play(test, weights, 2, args.parallel, "test")),
    }
    print({name: result[name] for name in result if name != "updates"})
    text = json.dumps(result, indent=1)
    (args.out / "trial.json").write_text(text, encoding="utf-8", newline="\n")
    (args.out / "trial.svg").write_text(chart(lines), encoding="utf-8", newline="\n")
    return 0


def chart(lines: Sequence[dict[str, object]], width: int = 4) -> str:
    """Each point stands for several updates."""
    names, passed, right = [], [], []
    for start in range(0, len(lines), width):
        part = lines[start : start + width]
        tries = [int(str(line["tries"])) for line in part]
        good = sum(float(str(x["passed"])) * n for x, n in zip(part, tries, strict=True))
        low, high = wilson(round(good), sum(tries))
        habits = [line["habits"] for line in part]
        share = fmean(h[HABITS[0]] for h in habits if isinstance(h, dict))
        names.append(f"{start + 1}-{start + len(part)}")
        passed.append((good / sum(tries), low, high))
        right.append((share, share, share))
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 720 270" role="img" '
        'font-family="system-ui, sans-serif" font-size="13" fill="#1f2937">',
        "<title>Learning trial without an AI model</title>",
        '<rect width="720" height="270" fill="#ffffff"/>',
        *panel(50, "Forms passed", names, passed, 1.0, lambda v: f"{v:.0%}"),
        *panel(410, "Steps done right", names, right, 1.0, lambda v: f"{v:.0%}"),
        '<text x="360" y="262" text-anchor="middle" fill="#4b5563">'
        "Update, bars show 95% intervals. Not an AI model.</text>",
        "</svg>",
    ]
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    raise SystemExit(main())
