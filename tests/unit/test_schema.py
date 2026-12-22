from __future__ import annotations

import pytest
from pydantic import TypeAdapter, ValidationError

from webpilot.actions.schema import Action, Click

adapter: TypeAdapter[Action] = TypeAdapter(Action)


@pytest.mark.parametrize(
    "fields",
    [
        {"kind": "click", "element_id": 3},
        {"kind": "click", "x": 10, "y": 20},
        {"kind": "type", "element_id": 1, "text": "München"},
        {"kind": "select", "element_id": 1, "option": "ledig"},
        {"kind": "upload", "element_id": 1, "file": "nachweis.pdf"},
        {"kind": "scroll", "direction": "down"},
        {"kind": "navigate", "url": "http://localhost/"},
        {"kind": "wait", "ms": 100},
        {"kind": "ask_human", "question": "PLZ?"},
        {"kind": "finish", "summary": "fertig", "success": True},
    ],
)
def test_every_action_survives_a_round_trip(fields: dict[str, object]) -> None:
    action = adapter.validate_python(fields | {"reason": "because"})
    assert action.kind == fields["kind"]
    assert adapter.validate_json(action.model_dump_json()) == action


@pytest.mark.parametrize(
    "fields",
    [
        {"kind": "click"},
        {"kind": "click", "x": 1},
        {"kind": "click", "element_id": 1, "x": 1, "y": 1},
        {"kind": "wait", "ms": 60_000},
        {"kind": "scroll", "direction": "left"},
        {"kind": "run_script", "code": "alert(1)"},
        {"kind": "click", "element_id": 1, "extra": True},
    ],
)
def test_bad_actions_are_refused(fields: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        adapter.validate_python(fields | {"reason": "because"})


def test_a_reason_is_required() -> None:
    with pytest.raises(ValidationError):
        Click.model_validate({"element_id": 1})
