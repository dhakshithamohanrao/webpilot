"""Lets a policy try forms, several times each, and turns the points into advantages."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from statistics import fmean, pstdev
from typing import NamedTuple

import httpx
from pydantic import BaseModel

from evals.de_forms.checkers import Task
from training.reward import Score
from training.rl_env import FormEnv, Observation
from webpilot.actions.schema import Action
from webpilot.agent.prompts import load
from webpilot.models.base import ModelError
from webpilot.models.open_vlm import OpenVLM
from webpilot.models.structured import Answer, action_prompt

SMALLEST_SPREAD = 0.1
"""Without it, a group that differs by two steps would teach as much as one half of which failed."""


class Choice(NamedTuple):
    action: Action | None
    """None if the answer was not valid."""
    text: str
    """The answer as the model wrote it. This is what gets more or less likely. Empty if it was
    cut off."""


Policy = Callable[[Observation], Choice]


class Turn(BaseModel):
    system: str
    question: str
    image: bytes
    answer: str


class Rollout(BaseModel):
    group: str
    turns: list[Turn]
    score: Score
    status: str


class Job(NamedTuple):
    task: Task
    repeat: int

    @property
    def group(self) -> str:
        return f"{self.task.id}/{self.repeat}"


def play(env: FormEnv, job: Job, policy: Policy) -> Rollout:
    seen: Observation | None = env.reset(job.task, job.repeat)
    turns: list[Turn] = []
    while True:
        assert seen is not None  # noqa: S101
        choice = policy(seen)
        turns.append(
            Turn(
                system=load("system"),
                question=action_prompt(seen.goal, seen.page.render(), seen.history),
                image=seen.image,
                answer=choice.text,
            )
        )
        outcome = env.step(choice.action)
        if outcome.done:
            assert outcome.score is not None  # noqa: S101
            return Rollout(group=job.group, turns=turns, score=outcome.score, status=outcome.status)
        seen = outcome.observation


def collect(
    jobs: Sequence[Job], make_policy: Callable[[Job], Policy], *, size: int, parallel: int
) -> list[Rollout]:
    """`size` tries for each job. A try whose browser crashes is repeated once, then left out."""

    def one(job: Job) -> Rollout | None:
        for _ in range(2):
            env = FormEnv()
            try:
                return play(env, job, make_policy(job))
            except RuntimeError as error:
                print(f"crash {job.group}: {error} ({error.__cause__!r})", flush=True)
            finally:
                env.close()
        return None

    with ThreadPoolExecutor(parallel) as pool:
        found = pool.map(one, [job for job in jobs for _ in range(size)])
        return [rollout for rollout in found if rollout is not None]


def advantages(rollouts: Sequence[Rollout]) -> list[float]:
    """How much better each try was than the average try at the same form."""
    groups: dict[str, list[float]] = {}
    for rollout in rollouts:
        groups.setdefault(rollout.group, []).append(rollout.score.total)
    return [
        (rollout.score.total - fmean(groups[rollout.group]))
        / max(pstdev(groups[rollout.group]), SMALLEST_SPREAD)
        for rollout in rollouts
    ]


class ServedPolicy:
    """The model as vLLM serves it, with some chance in its answers."""

    def __init__(
        self,
        url: str,
        model: str,
        temperature: float,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._model = _Sampling(url, model, temperature, transport)

    def __call__(self, seen: Observation) -> Choice:
        try:
            proposal, _ = self._model.propose_action(
                seen.goal, seen.page, seen.image, seen.history, timeout_s=300
            )
        except ModelError:
            if not self._model.answered:
                raise RuntimeError("the model server does not answer") from None
            return Choice(None, self._model.last)
        return Choice(proposal.action, self._model.last)


class _Sampling(OpenVLM):
    def __init__(
        self, url: str, model: str, temperature: float, transport: httpx.BaseTransport | None
    ) -> None:
        super().__init__(
            model, url=url, usd_per_hour=0, transport=transport, temperature=temperature
        )
        self.last, self.answered = "", False

    def _call(self, *args: object, **more: object) -> Answer:
        self.last, self.answered = "", False
        answer = super()._call(*args, **more)  # type: ignore[arg-type]
        self.last, self.answered = answer.text, True
        return answer
