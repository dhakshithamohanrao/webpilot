"""Keeps what a model was given and what it answered, to learn from later.

Unlike the run folders, recordings are not masked. They are only made on the practice websites,
where every person is made up.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from webpilot.agent.state import AgentState
from webpilot.memory.experience import Experience
from webpilot.models.base import Proposal, Usage, Verdict, VisionLLM
from webpilot.perception.page_state import PageState


class RecordingModel:
    """Passes everything on to `model` and writes down each question for a next action."""

    def __init__(self, model: VisionLLM, folder: Path) -> None:
        self.name = model.name
        self._model = model
        self._folder = folder
        shutil.rmtree(folder, ignore_errors=True)  # left over from a crashed try
        folder.mkdir(parents=True)
        self._steps: list[dict[str, object]] = []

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
        proposal, usage = self._model.propose_action(
            goal, page_state, image, history, timeout_s=timeout_s, experience=experience
        )
        picture = f"{len(self._steps):03d}.png"
        (self._folder / picture).write_bytes(image)
        self._steps.append(
            {
                "goal": goal,
                "page": page_state.render(),
                "history": list(history),
                "image": picture,
                "proposal": proposal.model_dump(mode="json"),
            }
        )
        return proposal, usage

    def check(
        self, expectation: str, page_state: PageState, image: bytes, *, timeout_s: float
    ) -> tuple[Verdict, Usage]:
        return self._model.check(expectation, page_state, image, timeout_s=timeout_s)

    def save(self, state: AgentState, about: dict[str, object]) -> None:
        """Only a saved recording counts. `ok` says whether the step had its effect."""
        for step, record in zip(self._steps, state.steps, strict=False):
            step["ok"] = record.check.outcome == "ok"
        text = json.dumps(about | {"steps": self._steps}, ensure_ascii=False, indent=1)
        (self._folder / "recording.json").write_text(text, encoding="utf-8", newline="\n")
