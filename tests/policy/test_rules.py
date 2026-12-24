"""The rules on their own: each one allows and refuses the right things, and none is idle."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import BaseModel

from webpilot.policy.engine import ENGINE, RULES, PolicyEngine


class Case(BaseModel):
    rule: str
    action: str
    facts: dict[str, Any]
    allowed: bool


CASES = [
    Case.model_validate(case)
    for case in yaml.safe_load(Path(__file__).with_name("cases.yaml").read_text(encoding="utf-8"))
]
PARTS = re.findall(r'(@id\("([^"]+)"\)[^;]+;)', RULES)
NAMES = [name for _, name in PARTS]


@pytest.mark.parametrize("case", CASES, ids=lambda c: f"{c.rule}-{'yes' if c.allowed else 'no'}")
def test_the_rules_answer_as_written_down(case: Case) -> None:
    assert ENGINE.decide(case.action, case.facts).allowed == case.allowed


def test_every_rule_has_a_name_and_both_kinds_of_cases() -> None:
    assert len(NAMES) == len(set(NAMES)) == len(re.findall(r"^(permit|forbid)", RULES, re.M))
    for name in NAMES:
        assert {case.allowed for case in CASES if case.rule == name} == {True, False}, name
    assert {case.rule for case in CASES} == set(NAMES)


@pytest.mark.parametrize("name", NAMES)
def test_no_rule_can_be_deleted_unnoticed(name: str) -> None:
    text = next(part for part, found in PARTS if found == name)
    without = PolicyEngine(RULES.replace(text, ""))
    assert any(without.decide(c.action, c.facts).allowed != c.allowed for c in CASES)


def test_the_answer_names_the_rule_that_decided() -> None:
    facts = {"listed": False, "sends": True, "may_send": False}
    assert ENGINE.decide("load", facts).rules == (
        "no-sending-during-a-harmless-step", "the-agent-stays-on-its-website",
    )  # fmt: skip
    assert ENGINE.decide("attach", {"named": False}).rules == ("nothing-allows-it",)


@pytest.mark.parametrize(
    ("action", "facts"),
    [
        ("launch", {}),
        ("load", {}),
        ("load", {"listed": "yes", "sends": False, "may_send": True}),
        ("attach", {"named": True, "extra": 1}),
        ("click", {"label": "read", "warned": False}),
    ],
)
def test_an_unclear_question_is_a_no(action: str, facts: dict[str, Any]) -> None:
    assert not ENGINE.decide(action, facts).allowed


def test_broken_rules_stop_the_program() -> None:
    with pytest.raises(ValueError, match="broken"):
        PolicyEngine('permit (principal, action == Action::"load", resource) when {context.typo};')
