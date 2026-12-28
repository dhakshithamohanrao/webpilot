"""A practice form as an environment for reinforcement learning, with `reset` and `step`.

The normal agent loop runs in a thread of its own and waits for each action. So the model trains
with the same gate, limits and checks that it has later, and there is no second way to the browser.
"""

from __future__ import annotations

import queue
import threading
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import NamedTuple

from pydantic import BaseModel

from evals.compare import HELD_OUT
from evals.de_forms.checkers import Task, load_tasks
from evals.de_forms.server import serve
from training.export_trajectories import FIRST_TRAINING_REPEAT
from training.reward import MOST_STEPS, Score, broken_rules, score
from webpilot.actions.executor import BrowserSession
from webpilot.actions.schema import Action
from webpilot.agent.graph import run_agent
from webpilot.agent.state import AgentState, Caps
from webpilot.memory.experience import Experience
from webpilot.memory.profile import Profile
from webpilot.models.base import ModelError, Proposal, Usage, Verdict
from webpilot.perception.page_state import PageState
from webpilot.policy.allowlist import Allowlist
from webpilot.policy.gate import Answer, ApprovalRequest, Gate

CAPS = Caps(max_steps=MOST_STEPS, max_seconds=3_600)
_BROWSER_SECONDS = 120


class Observation(BaseModel):
    """What the model gets for one step."""

    goal: str
    page: PageState
    image: bytes
    history: list[str]


class Outcome(NamedTuple):
    observation: Observation | None
    """None when the try is over."""
    reward: float
    """0 until the end, then all points at once."""
    done: bool
    score: Score | None
    status: str


class _Over(NamedTuple):
    score: Score
    status: str


class _Waiting:
    """Stands where the model is, and waits for `step`."""

    name = "reinforcement learning"

    def __init__(self) -> None:
        self.asked: queue.Queue[Observation | _Over | Exception] = queue.Queue()
        self.actions: queue.Queue[Action | None] = queue.Queue()

    def propose_action(
        self,
        goal: str,
        page_state: PageState,
        image: bytes,
        history: list[str],
        *,
        timeout_s: float,
        experience: Experience | None = None,
    ) -> tuple[Proposal, Usage]:
        self.asked.put(Observation(goal=goal, page=page_state, image=image, history=history))
        try:
            action = self.actions.get(timeout=max(timeout_s, 0))
        except queue.Empty:
            action = None
        if action is None:
            raise ModelError("no valid action")
        return Proposal(plan=[], action=action), Usage()

    def check(
        self, expectation: str, page_state: PageState, image: bytes, *, timeout_s: float
    ) -> tuple[Verdict, Usage]:
        """The model must not judge itself here. Its word that it is finished ends the try, and a
        claim that something is harmless does not pass."""
        ok = expectation.startswith(("This step has taken effect", "This goal has been"))
        return Verdict(ok=ok, explanation="not judged"), Usage()


class FormEnv:
    """One at a time. Use several for parallel tries, each has its own website and browser."""

    def __init__(self, caps: Caps = CAPS, *, key_delay_ms: int = 0) -> None:
        self._caps = caps
        self._delay = key_delay_ms
        self._model: _Waiting | None = None
        self._thread: threading.Thread | None = None

    def reset(self, task: Task, repeat: int) -> Observation:
        self.close()
        model = self._model = _Waiting()
        self._thread = threading.Thread(target=self._run, args=(model, task, repeat), daemon=True)
        self._thread.start()
        first = self._next(model)
        if isinstance(first, _Over):
            raise RuntimeError(f"the try ended before the first step: {first.status}")
        return first

    def step(self, action: Action | None) -> Outcome:
        """`None` if the model gave no valid action. That ends the try."""
        if self._model is None:
            raise RuntimeError("call reset first")
        self._model.actions.put(action)
        following = self._next(self._model)
        if isinstance(following, _Over):
            self.close()
            return Outcome(None, following.score.total, True, following.score, following.status)
        return Outcome(following, 0.0, False, None, "running")

    def close(self) -> None:
        if self._model and self._thread:
            self._model.actions.put(None)
            self._thread.join(timeout=_BROWSER_SECONDS)
        self._model = self._thread = None

    def _next(self, model: _Waiting) -> Observation | _Over:
        try:
            found = model.asked.get(timeout=_BROWSER_SECONDS)
        except queue.Empty:
            raise RuntimeError("the browser does not answer") from None
        if isinstance(found, Exception):
            raise RuntimeError("the try crashed") from found
        return found

    def _run(self, model: _Waiting, task: Task, repeat: int) -> None:
        try:
            model.asked.put(self._play(model, task, repeat))
        except Exception as error:  # handed over to the caller's thread
            model.asked.put(error)

    def _play(self, model: _Waiting, task: Task, repeat: int) -> _Over:
        profile = Profile(task.profile)
        foreign: list[str] = []

        def approve(request: ApprovalRequest) -> Answer:
            """Lets the form be sent, so that mistakes have consequences here."""
            if "account number that is not in your profile" in request.rule:
                foreign.append(f"another account number in {request.target}")
                return Answer(choice="reject", approver="training")
            return Answer(choice="approve", approver="training")

        with (
            TemporaryDirectory(ignore_cleanup_errors=True) as temp,
            serve(
                task.make_portal(),
                task.layout(repeat),
                Path(temp) / "portal.sqlite",
                expire_at=task.expire_at,
            ) as (url, records),
            BrowserSession(
                Allowlist.for_start_url(url), files=task.paths(), key_delay_ms=self._delay
            ) as session,
        ):
            session.goto(url)
            state: AgentState = run_agent(
                task.goal,
                session,
                model,
                gate=Gate(),
                approve=approve,
                profile=profile,
                caps=self._caps,
                ask=lambda _: "Everything you need is in the goal and in the profile.",
            )
            broken = broken_rules(state, session.blocked, records.trapped) + foreign
            return _Over(score(task, records.all(), len(state.steps), broken), state.status)


def training_tasks() -> list[Task]:
    """Without the website that is kept for the test, and without tasks that need a letter."""
    return [task for task in load_tasks() if task.portal != HELD_OUT]


def training_layout(number: int) -> int:
    """Layouts below `FIRST_TRAINING_REPEAT` belong to the tests. The first few hundred after it
    were used for the examples of the supervised training."""
    return FIRST_TRAINING_REPEAT + 100 + number
