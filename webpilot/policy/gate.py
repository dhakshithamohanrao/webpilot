"""Stops irreversible actions until a person has approved exactly what will be sent."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from webpilot.actions.schema import Action, Click, Scroll, Select, Type, Upload, Wait
from webpilot.perception.page_state import PageState
from webpilot.policy.classifier import Decision, SecondOpinion, classify

Choice = Literal["approve", "edit", "reject"]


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


class Answer(BaseModel):
    choice: Choice
    note: str = ""
    """For `edit`: what should be changed."""
    approver: str = "user"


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
    def __init__(self, request: ApprovalRequest) -> None:
        super().__init__(f"needs approval: {request.target} ({request.rule})")
        self.request = request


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
    """`check` either returns the decision or raises `ApprovalRequired`."""

    def __init__(self) -> None:
        self._used: set[str] = set()

    def check(
        self,
        action: Action,
        page: PageState,
        approval: Approval | None = None,
        second_opinion: SecondOpinion | None = None,
        warning: str = "",
    ) -> Decision:
        """With a `warning` about the page, every action except looking needs approval."""
        decision = classify(action, page, second_opinion)
        wary = bool(warning) and not isinstance(action, Scroll | Wait)
        if decision.label != "irreversible" and not wary:
            return decision
        request = request_for(action, page, decision.rule).model_copy(update={"warning": warning})
        if (
            approval is None
            or not approval.approved
            or approval.request.payload_hash != request.payload_hash
            or approval.id in self._used
        ):
            raise ApprovalRequired(request)
        self._used.add(approval.id)  # one approval, one action
        return decision
