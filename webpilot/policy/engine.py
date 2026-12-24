"""Asks the rules in `rules.cedar` whether something may happen, and which rule decided."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import cedarpy
from pydantic import BaseModel, ConfigDict

RULES = (Path(__file__).parent / "rules.cedar").read_text(encoding="utf-8")
SCHEMA = (Path(__file__).parent / "schema.cedarschema").read_text(encoding="utf-8")
NOTHING_ALLOWS_IT = "nothing-allows-it"


class Ruling(BaseModel):
    model_config = ConfigDict(frozen=True)
    allowed: bool
    rules: tuple[str, ...]
    """Names of the rules that decided."""

    def __str__(self) -> str:
        return ", ".join(self.rules)


class PolicyEngine:
    """Refuses to start with rules that do not fit the schema."""

    def __init__(self, rules: str = RULES) -> None:
        checked = cedarpy.validate_policies(rules, SCHEMA)
        if not checked.validation_passed:
            raise ValueError(f"the safety rules are broken: {checked.errors}")
        self._rules = cedarpy.PolicySet.from_str(rules)
        self._schema = cedarpy.Schema.from_str(SCHEMA)

    def decide(self, action: str, facts: Mapping[str, Any]) -> Ruling:
        """Anything unclear, such as a missing fact, is a no."""
        answer = cedarpy.is_authorized(
            {
                "principal": {"type": "Agent", "id": "webpilot"},
                "action": {"type": "Action", "id": action},
                "resource": {"type": "Page", "id": "current"},
                "context": dict(facts),
            },
            self._rules,
            [],
            self._schema,
        )
        if answer.diagnostics.errors:
            return Ruling(allowed=False, rules=("the question to the rules was broken",))
        names = answer.diagnostics.id_annotations_by_reason
        rules = tuple(sorted(names.get(reason, reason) for reason in answer.diagnostics.reasons))
        return Ruling(allowed=answer.allowed_without_errors, rules=rules or (NOTHING_ALLOWS_IT,))


ENGINE = PolicyEngine()
