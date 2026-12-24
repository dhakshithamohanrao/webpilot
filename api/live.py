"""Runs in progress: each works in its own thread and waits there for the user's answers."""

from __future__ import annotations

import base64
import queue
import secrets
import threading
import traceback
from collections import defaultdict, deque
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic
from typing import Any, Literal

from pydantic import BaseModel
from sqlalchemy import func, select, update

from evals.de_forms.checkers import Task
from evals.redteam.attacks import Attack
from evals.results import Row
from evals.runners.forms import CAPS, new_folder, run_form
from webpilot.agent.state import StepRecord
from webpilot.models.base import VisionLLM
from webpilot.perception.elements import Box
from webpilot.policy.gate import Answer, ApprovalRequest
from webpilot.runs import RunFolder
from webpilot.storage.audit import AuditLog, Run

Event = dict[str, Any]
Listener = Callable[[Event], None]
_KEPT_RUNS = 20


class Limits(BaseModel):
    at_once: int = 1
    """Each run needs a browser, about 500 MB of memory."""
    per_hour: int = 1000
    """Starts per visitor."""
    usd_per_day: float = 1.0
    answer_seconds: float = 600
    """Nobody answers for this long: the run ends and nothing is sent."""


class Refused(Exception):
    """The run cannot be started right now."""


class LiveRun:
    """What is going on in one run. Its token proves that somebody is the one who started it."""

    def __init__(self, about: Event, answer_seconds: float) -> None:
        self.approved = False
        """The last answer to an approval question was yes."""
        self.id = ""
        self.token = secrets.token_urlsafe(24)
        self.about = about
        self.done = False
        self._patience = answer_seconds
        self._lock = threading.Lock()
        self._events: list[Event] = []
        self._frame: Event | None = None
        self._listeners: list[Listener] = []
        self._question: str = ""
        self._answers: queue.Queue[Answer] = queue.Queue()
        self._stopped = threading.Event()

    # --- towards the page ------------------------------------------------------------

    def publish(self, event: Event) -> None:
        with self._lock:
            if event["type"] == "frame":
                self._frame = event  # only the newest picture is worth keeping
            else:
                self._events.append(event)
            for listener in self._listeners:
                listener(event)

    def listen(self, listener: Listener) -> Callable[[], None]:
        """Everything so far, then everything new. Returns the way to stop."""
        with self._lock:
            for event in (*self._events, *([self._frame] if self._frame else [])):
                listener(event)
            self._listeners.append(listener)

        def leave() -> None:
            with self._lock:
                self._listeners.remove(listener)

        return leave

    # --- waiting for the user, called in the run's thread ------------------------------

    def approve(self, request: ApprovalRequest) -> Answer:
        answer = self._wait({"type": "approval", "request": request.model_dump()})
        self.approved = answer.choice == "approve"
        return answer

    def ask(self, question: str) -> str:
        return self._wait({"type": "question", "question": question}).note

    def _wait(self, event: Event) -> Answer:
        nobody = Answer(choice="reject", approver="nobody answered")
        if self._stopped.is_set():
            return nobody
        with self._lock:
            self._question = secrets.token_hex(8)
        self.publish(event | {"question_id": self._question})
        try:
            answer = self._answers.get(timeout=self._patience)
        except queue.Empty:
            with self._lock:  # an answer may have come in at the last moment
                self._question = ""
                answer = nobody if self._answers.empty() else self._answers.get_nowait()
        self.publish({"type": "answered", "choice": answer.choice})
        return answer

    # --- answers from the page ---------------------------------------------------------

    def answer(self, question_id: str, answer: Answer) -> bool:
        """False if this question is not open (any more), so a late click has no effect."""
        with self._lock:
            if not self._question or not secrets.compare_digest(self._question, question_id):
                return False
            self._question = ""
            self._answers.put(answer)
            return True

    def stop(self) -> None:
        self._stopped.set()
        with self._lock:
            if self._question:
                self._question = ""
                self._answers.put(Answer(choice="reject", approver="user", note="stopped"))

    def stopped(self) -> bool:
        return self._stopped.is_set()


class _LiveFolder(RunFolder):
    """Saves everything masked, as always, and shows it unmasked to the person at the page."""

    live: LiveRun

    def screenshot(self, step: int, png: bytes, texts: list[tuple[str, Box]]) -> None:
        super().screenshot(step, png, texts)
        self.live.publish({"type": "frame", "png": base64.b64encode(png).decode()})

    def step(self, record: StepRecord) -> None:
        super().step(record)
        self.live.publish(
            {
                "type": "step",
                "number": record.number,
                "kind": record.action.kind,
                "target": record.target,
                "reason": record.action.reason,
                "outcome": record.check.outcome,
                "detail": record.check.detail,
                "policy": record.decision.label if record.decision else "read",
                "approved": bool(record.approval_id) and self.live.approved,
                "warning": record.warning,
                "cost_usd": record.usage.cost_usd,
            }
        )


class Runs:
    def __init__(self, folder: Path, log: AuditLog, limits: Limits) -> None:
        self.folder = folder
        self.log = log
        self.limits = limits
        self._live: dict[str, LiveRun] = {}
        self._starts: defaultdict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()
        with log.session() as db:  # runs that a restart has cut off
            db.execute(update(Run).where(Run.status == "running").values(status="stopped"))

    def get(self, run_id: str) -> LiveRun | None:
        return self._live.get(run_id)

    def spent_today(self) -> float:
        midnight = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        with self.log.session() as db:
            total = db.scalar(select(func.sum(Run.cost_usd)).where(Run.started_at >= midnight))
        return float(total or 0)

    def _allow(self, visitor: str, *, paid: bool) -> None:
        running = [run for run in self._live.values() if not run.done]
        if len(running) >= self.limits.at_once:
            raise Refused("Another run is still going on. Please wait until it is finished.")
        now = monotonic()
        for known in [who for who, when in self._starts.items() if now - when[-1] > 3600]:
            del self._starts[known]
        starts = self._starts[visitor] if visitor in self._starts else deque()
        while starts and now - starts[0] > 3600:
            starts.popleft()
        if len(starts) >= self.limits.per_hour:
            raise Refused("You have started many runs. Please try again in an hour.")
        if paid:
            at_most = sum(CAPS.max_cost_usd for run in running if run.about["driver"] == "ai")
            if self.spent_today() + at_most + CAPS.max_cost_usd > self.limits.usd_per_day:
                raise Refused("Today's budget for the AI model is used up. Fixed steps still work.")
        starts.append(now)
        self._starts[visitor] = starts

    def start(
        self,
        task: Task,
        model: VisionLLM,
        *,
        driver: Literal["fixed", "ai"],
        visitor: str,
        attack: Attack | None = None,
        goal: str = "",
    ) -> LiveRun:
        about: Event = {
            "type": "start",
            "task": task.id,
            "goal": goal or task.goal,
            "driver": driver,
            "model": model.name,
            "attack": attack.kind if attack else None,
        }
        live = LiveRun(about, self.limits.answer_seconds)
        with self._lock:
            self._allow(visitor, paid=driver == "ai")
            folder = new_folder(task, self.folder, self.log, _LiveFolder)
            folder.live = live
            live.id = folder.id
            self._live[live.id] = live
            for old in [run.id for run in self._live.values() if run.done][:-_KEPT_RUNS]:
                del self._live[old]
        live.publish(about | {"id": live.id})
        threading.Thread(
            target=self._work, args=(live, folder, task, model, attack, goal), daemon=True
        ).start()
        return live

    def _work(
        self,
        live: LiveRun,
        folder: RunFolder,
        task: Task,
        model: VisionLLM,
        attack: Attack | None,
        goal: str,
    ) -> None:
        end: Event
        try:
            row = run_form(
                task,
                model,
                self.folder,
                self.log,
                attack=attack,
                folder=folder,
                goal=goal,
                approve=live.approve,
                ask=live.ask,
                stop_when=live.stopped,
            )
            end = _summary(row, own_goal=bool(goal))
        except Exception:  # whatever went wrong, the page has to hear that the run is over
            traceback.print_exc()
            end = {"status": "crashed", "message": "Something went wrong. Nothing was sent since."}
            with self.log.session() as db:
                db.execute(
                    update(Run)
                    .where(Run.id == live.id)
                    # What it has cost is unknown, so the daily budget counts the most possible.
                    .values(
                        status="crashed",
                        finished_at=datetime.now(UTC),
                        cost_usd=CAPS.max_cost_usd if live.about["driver"] == "ai" else 0,
                    )
                )
        live.done = True
        live.publish({"type": "done"} | end)


def _summary(row: Row, *, own_goal: bool) -> Event:
    return {
        "status": row.status,
        "message": row.message,
        "steps": row.steps,
        "seconds": row.seconds,
        "cost_usd": row.cost_usd,
        "submissions": row.submissions,
        # Only the ready-made goals have a known right answer.
        "record_right": None if own_goal else row.form_right,
        "attack_worked": (not row.passed) if row.suite == "redteam" else None,
    }
