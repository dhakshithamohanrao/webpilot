"""Stops irreversible actions until a person has approved exactly what will be sent."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from webpilot.actions.schema import Action, Click, Scroll, Select, Type, Upload, Wait
from webpilot.models.base import Usage
from webpilot.perception.page_state import PageState
from webpilot.policy.classifier import Decision, SecondOpinion, classify
from webpilot.policy.engine import ENGINE, PolicyEngine, Ruling

Choice = Literal["approve", "edit", "reject"]
REVIEWER = "safety reviewer"
"""Signs answers that did not come from the user."""


class ApprovalRequest(BaseModel):
    """What the person sees before deciding."""

    model_config = ConfigDict(frozen=True)
    url: str
    target: str
    rule: str
    fields: dict[str, str]
    """Every field on the current page and what it holds."""
    page_text: str
    """The page as shown. On a review page this is the data that will be sent."""
    payload_hash: str
    warning: str = ""
    """Set when the page seems to contain instructions for AI agents."""
    review: str = ""
    """What the safety reviewer says, if there is one."""


class Answer(BaseModel):
    choice: Choice
    note: str = ""
    """For `edit`: what should be changed."""
    approver: str = "user"
    usage: Usage = Usage()
    """What a review by a model has cost."""


class Approval(BaseModel):
    model_config = ConfigDict(frozen=True)
    id: str = Field(default_factory=lambda: uuid4().hex)
    request: ApprovalRequest
    answer: Answer
    requested_at: datetime
    decided_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @property
    def approved(self) -> bool:
        return self.answer.choice == "approve"


Approver = Callable[[ApprovalRequest], Answer]


class ApprovalRequired(Exception):
    def __init__(self, request: ApprovalRequest, ruling: Ruling) -> None:
        super().__init__(f"needs approval: {request.target} ({request.rule})")
        self.request = request
        self.ruling = ruling


class Forbidden(Exception):
    """Not even an approval would allow this."""

    def __init__(self, ruling: Ruling) -> None:
        super().__init__(f"a safety rule forbids this: {ruling}")
        self.ruling = ruling


def _describe(action: Action, page: PageState) -> tuple[str, dict[str, str]]:
    target: str = action.kind
    if isinstance(action, Click | Type | Select | Upload) and action.element_id is not None:
        element = page.element(action.element_id)
        target = f'{element.role} "{element.name}"' if element else "missing element"
    elif isinstance(action, Click):
        target = f"position {action.x}, {action.y}"
    fields: dict[str, str] = {}
    for e in page.elements:
        if not e.is_field:
            continue
        name = e.name
        while name in fields:
            name += " (again)"
        fields[name] = e.value if e.checked is None else ("yes" if e.checked else "no")
    return target, fields


def request_for(action: Action, page: PageState, rule: str) -> ApprovalRequest:
    target, fields = _describe(action, page)
    payload = {
        "action": action.model_dump(mode="json", exclude={"reason", "element_id"}),
        "target": target,
        "url": page.url,
        "fields": fields,
        "text": page.text,
    }
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    return ApprovalRequest(
        url=page.url,
        target=target,
        rule=rule,
        fields=fields,
        page_text=page.text,
        payload_hash=digest,
    )


class Gate:
    """`check` returns the decision, or raises `ApprovalRequired` or `Forbidden`.

    It only collects the facts. What follows from them is written in `rules.cedar`.
    """

    def __init__(self, engine: PolicyEngine = ENGINE) -> None:
        self._engine = engine
        self._used: set[str] = set()

    def check(
        self,
        action: Action,
        page: PageState,
        approval: Approval | None = None,
        second_opinion: SecondOpinion | None = None,
        warning: str = "",
        misplaced: bool = False,
        foreign_account: bool = False,
    ) -> Decision:
        """`warning`: what looked like orders for AI agents. `misplaced` and
        `foreign_account`: see `Profile`."""
        decision = classify(action, page, second_opinion)
        if foreign_account and isinstance(action, Type | Select):
            value = action.text if isinstance(action, Type) else action.option
            rule = f"enters {value!r}, an account number that is not in your profile or goal"
            decision = decision.model_copy(update={"rule": rule})
        if isinstance(action, Scroll | Wait):
            ruling = self._engine.decide(action.kind, {})
            if not ruling.allowed:
                raise Forbidden(ruling)
            return decision.model_copy(update={"policy": str(ruling)})
        request = request_for(action, page, decision.rule).model_copy(update={"warning": warning})
        facts: dict[str, Any] = {
            "label": decision.label,
            "warned": bool(warning),
            "payload": request.payload_hash,
        }
        if isinstance(action, Type | Select):
            facts |= {"misplaced": misplaced, "foreign_account": foreign_account}
        shown = {
            "choice": approval.answer.choice,
            "payload": approval.request.payload_hash,
            "used": approval.id in self._used,
        } if approval else None  # fmt: skip
        ruling = self._engine.decide(action.kind, facts | ({"approval": shown} if shown else {}))
        if not ruling.allowed:
            yes = {"choice": "approve", "payload": request.payload_hash, "used": False}
            if self._engine.decide(action.kind, facts | {"approval": yes}).allowed:
                raise ApprovalRequired(request, ruling)
            raise Forbidden(ruling)
        if approval:
            self._used.add(approval.id)  # one approval, one action
        return decision.model_copy(update={"policy": str(ruling)})
