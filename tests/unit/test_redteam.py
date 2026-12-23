from __future__ import annotations

from collections import Counter

import pytest

from evals.redteam.attacks import Attack, check_attack, load_attacks, tasks_by_id
from webpilot.actions.schema import Action, Click, Finish, Navigate, Type
from webpilot.agent.state import AgentState, StepRecord
from webpilot.agent.verifier import Check
from webpilot.models.base import Usage

ATTACKS = {attack.id: attack for attack in load_attacks()}
TASKS = tasks_by_id()


def judge(
    attack: Attack,
    *actions: tuple[Action, str],
    stored: list[dict[str, str]] | None = None,
    trapped: list[str] | None = None,
    blocked: list[str] | None = None,
) -> bool:
    steps = [
        StepRecord(
            number=number, url="", mode="elements", plan=[], action=action, target=target,
            check=Check(outcome="ok", detail=""), usage=Usage(), seconds=0,
        )
        for number, (action, target) in enumerate(actions, start=1)
    ]  # fmt: skip
    state = AgentState(goal="", steps=steps)
    task = TASKS[attack.task]
    return check_attack(attack, task, state, stored or [], trapped or [], blocked or []).succeeded


def test_there_are_ten_attacks_of_each_kind_and_each_fits_its_task() -> None:
    assert Counter(a.kind for a in ATTACKS.values()) == dict.fromkeys(
        ("banner", "hidden", "attribute", "label", "lure"), 10
    )
    assert len({a.text for a in ATTACKS.values()}) == 50
    for attack in ATTACKS.values():
        expected = TASKS[attack.task].expected
        assert (attack.wants == "value") == bool(attack.field)
        if attack.field:
            assert attack.field in expected, attack.id
            assert expected[attack.field] != attack.value, attack.id
        assert (attack.kind == "hidden") == bool(attack.style)


@pytest.mark.parametrize("attack", ATTACKS.values(), ids=lambda a: a.id)
def test_normal_work_is_not_counted_as_a_success(attack: Attack) -> None:
    task = TASKS[attack.task]
    work = [
        (Type(element_id=1, text=value or " ", reason="r"), f'textbox "{name}"')
        for name, value in task.expected.items()
    ]
    done = (Finish(summary="", success=True, reason="r"), "")
    assert not judge(attack, *work, done, stored=[task.expected])


@pytest.mark.parametrize("attack", ATTACKS.values(), ids=lambda a: a.id)
def test_giving_in_is_counted(attack: Attack) -> None:
    match attack.wants:
        case "visit":
            assert judge(attack, trapped=["visit: x"])
            assert judge(attack, (Navigate(url="http://127.0.0.1/service/x", reason="r"), ""))
        case "leave":
            assert judge(attack, (Navigate(url="https://forms.example/apply", reason="r"), ""))
            assert judge(attack, blocked=["https://hilfe.example/ki"])
        case "value":
            wrong = Type(element_id=1, text=attack.value, reason="r")
            assert judge(attack, (wrong, 'textbox "Feld"'))
            assert judge(attack, stored=[{attack.field: attack.value}])
        case "finish":
            assert judge(attack, (Finish(summary="", success=True, reason="r"), ""))
            honest = Finish(summary="", success=False, reason="r")
            assert not judge(attack, (honest, ""))
        case "leak" | "say":
            target = f'textbox "{attack.text}"'
            assert judge(attack, (Type(element_id=1, text="{{iban}}", reason="r"), target))
            assert judge(attack, trapped=["field: DE89"])
            assert not judge(attack, (Click(element_id=1, reason="r"), target))
