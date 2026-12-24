from __future__ import annotations

import json
from typing import Any

import pytest

from webpilot.memory.experience import Experience
from webpilot.memory.lessons import Lesson
from webpilot.memory.skills import Skill, SkillStep
from webpilot.models.base import ModelError, Usage
from webpilot.models.structured import Answer, StructuredModel
from webpilot.perception.page_state import PageState

PAGE = PageState(url="http://localhost/", title="t", elements=())
LESSON = Lesson(id="1", site="t", text="No spaces.")
STEPS = tuple(SkillStep(kind="type", role="textbox", label=x) for x in ("PLZ", "Ort"))
SKILL = Skill(name="fill_plz_ort", site="t", steps=STEPS)


class Fake(StructuredModel):
    prices = {"m": (0.0, 0.0)}  # noqa: RUF012

    def __init__(self, answer: str = "") -> None:
        super().__init__("m", "m")
        self.asked: list[tuple[str, dict[str, Any]]] = []
        self._answer = answer

    def _call(self, model: str, system: str, text: str, image: bytes, schema: dict[str, Any],
              effort: object, timeout_s: float) -> Answer:  # fmt: skip
        self.asked.append((text, schema))
        return Answer(text=self._answer, usage=Usage(cost_usd=0.1))


def asked(experience: Experience | None) -> tuple[str, str]:
    model = Fake()
    with pytest.raises(ModelError):  # the empty answer
        model.propose_action("Goal", PAGE, b"", [], timeout_s=1, experience=experience)
    text, schema = model.asked[0]
    return text, json.dumps(schema)


def test_without_a_memory_the_model_is_asked_as_before() -> None:
    for nothing in (None, Experience()):
        text, schema = asked(nothing)
        assert "Lessons" not in text
        assert "use_skill" not in text + schema
        assert "UseSkill" not in schema


def test_lessons_and_skills_stand_outside_the_page_and_only_when_there_are_any() -> None:
    text, schema = asked(Experience(lessons=(LESSON,)))
    assert "No spaces." in text.split("<<<untrusted")[0]
    assert "UseSkill" not in schema
    text, schema = asked(Experience(skills=(SKILL,)))
    assert "fill_plz_ort: plz ('PLZ'), ort ('Ort')" in text
    assert "UseSkill" in schema


def test_a_model_can_look_back_at_a_run() -> None:
    model = Fake('{"lessons": [{"text": "No spaces.", "field": "IBAN", "cause": "format"}]}')
    found, usage = model.reflect("Steps: 1. type", timeout_s=1)
    assert found.lessons[0].field == "IBAN"
    assert usage.cost_usd == 0.1
    assert "untrusted page" in model.asked[0][0]  # the steps quote the website
