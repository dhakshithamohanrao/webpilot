"""What the agents write to each other, in the message format of the A2A protocol, version 1.0.

All agents run inside one program, so nothing is sent over a network. The format is the one of
https://github.com/a2aproject/A2A, so that an agent could be moved out without changing it.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel

Agent = Literal["user", "planner", "form filler", "document reader", "safety reviewer"]
State = Literal[
    "TASK_STATE_WORKING",
    "TASK_STATE_COMPLETED",
    "TASK_STATE_FAILED",
    "TASK_STATE_INPUT_REQUIRED",
    "TASK_STATE_REJECTED",
]
Sink = Callable[[dict[str, Any]], None]


class Letterbox:
    """One per run. Everything that is sent also goes to the `sink`, which keeps the record."""

    def __init__(self, sink: Sink | None = None) -> None:
        self._sink = sink
        self._context = uuid4().hex
        self.sent: list[dict[str, Any]] = []

    def hand_over(self, sender: Agent, to: Agent, text: str, data: BaseModel | None = None) -> str:
        """Give `to` a new task. Returns the task's id."""
        task = uuid4().hex
        self._keep({"message": self._message(sender, to, task, text, data)})
        return task

    def report(
        self, task: str, sender: Agent, to: Agent, state: State, text: str,
        data: BaseModel | None = None,
    ) -> None:  # fmt: skip
        """Tell `to` how the task went."""
        self._keep(
            {
                "statusUpdate": {
                    "taskId": task,
                    "contextId": self._context,
                    "status": {
                        "state": state,
                        "message": self._message(sender, to, task, text, data),
                        "timestamp": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
                    },
                }
            }
        )

    def _message(
        self, sender: Agent, to: Agent, task: str, text: str, data: BaseModel | None
    ) -> dict[str, Any]:
        parts: list[dict[str, Any]] = [{"text": text}]
        if data is not None:
            parts.append({"data": data.model_dump(mode="json"), "mediaType": "application/json"})
        return {
            "messageId": uuid4().hex,
            "contextId": self._context,
            "taskId": task,
            "role": "ROLE_USER" if sender == "user" else "ROLE_AGENT",
            "parts": parts,
            "metadata": {"from": sender, "to": to},
        }

    def _keep(self, entry: dict[str, Any]) -> None:
        self.sent.append(entry)
        if self._sink:
            self._sink(entry)
