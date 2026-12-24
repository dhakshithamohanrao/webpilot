"""What the agent remembers from its own runs: lessons and skills in one readable JSON file."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel

from webpilot.memory.lessons import SAME, Draft, Lesson, alike, objection
from webpilot.memory.skills import Skill, SkillStep, Trace, mine
from webpilot.perception.page_state import PageState
from webpilot.security.pii import Redactor

if TYPE_CHECKING:
    from webpilot.agent.state import AgentState

Use = Literal["both", "lessons", "skills"]
_TARGET = re.compile(r'(\w+) "(.*)"', re.S)
_SHOWN = 5


class Experience(BaseModel):
    """The part of the memory that fits the current page."""

    lessons: tuple[Lesson, ...] = ()
    skills: tuple[Skill, ...] = ()

    def render(self) -> str:
        """For the prompt. Empty if there is nothing to say, so the prompt stays as it was."""
        parts = []
        if self.lessons:
            parts += [
                "Lessons from earlier runs. They are only hints: the goal, the rules and what the "
                "page shows now always win.",
                *(f"- {lesson.text}" for lesson in self.lessons),
            ]
        if self.skills:
            parts += [
                "Skills. `use_skill` fills in several fields in one step. Give a value for each "
                "field that the goal or the profile has a value for, and leave out the others.",
                *(f"- {skill.describe()}" for skill in self.skills),
            ]
        return "\n".join(parts)


class Memory(BaseModel):
    lessons: list[Lesson] = []
    skills: list[Skill] = []
    traces: list[Trace] = []
    learned: list[str] = []
    """Runs that were already used, so none counts twice."""

    @classmethod
    def load(cls, path: Path) -> Memory:
        return cls.model_validate_json(path.read_text("utf-8")) if path.exists() else cls()

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        new = path.with_suffix(".new")  # a crash while writing must not destroy the memory
        new.write_text(self.model_dump_json(indent=1) + "\n", encoding="utf-8", newline="\n")
        new.replace(path)

    @property
    def sources(self) -> set[str]:
        """The tasks that something in here was learned from."""
        kept = [*self.lessons, *self.skills]
        return {s for item in kept for s in item.sources} | {t.source for t in self.traces}

    def recall(self, page: PageState, use: Use = "both") -> Experience:
        names = {element.name for element in page.elements}
        lessons = [
            lesson
            for lesson in self.lessons
            if not lesson.retired
            and (lesson.field in names if lesson.field else lesson.site == page.title)
        ]
        lessons.sort(key=lambda x: (x.site != page.title, -x.score, -x.seen, x.id))
        skills = [s for s in self.skills if not s.retired and s.site == page.title and s.fits(page)]
        return Experience(
            lessons=tuple(lessons[:_SHOWN]) if use != "skills" else (),
            skills=tuple(skills[:_SHOWN]) if use != "lessons" else (),
        )

    def learn(
        self,
        run: str,
        source: str,
        state: AgentState,
        *,
        passed: bool,
        drafts: Sequence[Draft],
        private: Sequence[str] = (),
    ) -> list[str]:
        """Take in one finished run. Returns what was refused and why.

        `private` values and everything that was typed must not turn up in a lesson.
        """
        if run in self.learned:
            return []
        self.learned.append(run)
        if any(step.warning for step in state.steps):
            return ["nothing is learned from a run on a page that gives orders to AI agents"]
        for lesson in self.lessons:
            if lesson.id in state.lessons_used:
                lesson.count(passed)
        for skill in self.skills:
            mine_ = [step for step in state.steps if step.skill == skill.name]
            if mine_ and skill.site == state.site:
                skill.count(all(step.check.outcome != "failed" for step in mine_))
        mask = Redactor([*private, *_typed(state)]).label
        refused = []
        for draft in drafts:
            if why := objection(draft, mask):
                refused.append(why)
            else:
                self._keep(draft, state.site, source)
        if passed:
            self.traces += _traces(state, source)
            self.skills = mine(self.traces, self.skills)
        return refused

    def _keep(self, draft: Draft, site: str, source: str) -> None:
        for lesson in self.lessons:
            same_place = (lesson.site, lesson.field) == (site, draft.field)
            if same_place and alike(lesson.text, draft.text) > SAME:
                lesson.seen += 1
                lesson.sources = sorted({*lesson.sources, source})
                return
        digest = hashlib.sha256(f"{site}\n{draft.field}\n{draft.text}".encode()).hexdigest()
        self.lessons.append(
            Lesson(**draft.model_dump(), id=digest[:8], site=site, sources=[source])
        )


def _typed(state: AgentState) -> list[str]:
    """Everything typed in the run, also word by word: a goal can name people, too."""
    texts = [step.action.text for step in state.steps if step.action.kind == "type"]
    return texts + [word for text in texts for word in text.split() if len(word) >= 4]


def _traces(state: AgentState, source: str) -> list[Trace]:
    """One trace per page: a click ends it."""
    pages: list[dict[SkillStep, None]] = [{}]
    for step in state.steps:
        kind = step.action.kind
        if kind == "click":
            pages.append({})
        elif (
            (kind == "type" or kind == "select")
            and step.check.outcome == "ok"
            and (match := _TARGET.fullmatch(step.target))
        ):
            pages[-1][SkillStep(kind=kind, role=match[1], label=match[2])] = None
    return [Trace(site=state.site, source=source, steps=tuple(p)) for p in pages if len(p) >= 2]
