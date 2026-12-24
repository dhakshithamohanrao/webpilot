"""Random steps, pages and approvals against the gate, with a second opinion written in Python.

`tests/unit/test_gate.py` lets a whole agent loose on the practice websites. This test is smaller
and faster, so it can try many more combinations. WEBPILOT_FUZZ sets how many.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from webpilot.actions.schema import Action, Click, Navigate, Scroll, Select, Type, Upload, Wait
from webpilot.perception.elements import Box, Element
from webpilot.perception.page_state import PageState
from webpilot.policy.classifier import Decision, classify
from webpilot.policy.gate import (
    Answer,
    Approval,
    ApprovalRequest,
    ApprovalRequired,
    Forbidden,
    Gate,
    request_for,
)

CASES = int(os.environ.get("WEBPILOT_FUZZ", "1000"))
BOX = Box(x=0, y=0, width=1, height=1)
LABELS = st.sampled_from([
    "Weiter", "Zurück", "Absenden", "Jetzt kaufen", "Kostenpflichtig bestellen", "Los", "OK",
    "Nur notwendige Cookies", "Vorname", "IBAN", "Passwort", "", "Ab\u200bsenden", "ABSENDEN",
])  # fmt: skip
ELEMENTS = st.builds(
    Element,
    id=st.integers(1, 3),
    tag=st.sampled_from(["button", "a", "input", "select", "div"]),
    role=st.sampled_from(["button", "link", "textbox", "checkbox", "combobox"]),
    name=LABELS,
    text=st.one_of(st.just(""), LABELS),
    value=st.sampled_from(["", "a", "b"]),
    input_type=st.sampled_from(["", "text", "password", "checkbox"]),
    submits=st.booleans(),
    box=st.just(BOX),
)
PAGES = st.builds(
    PageState,
    url=st.sampled_from(["http://localhost/", "http://localhost/2"]),
    title=st.just(""),
    elements=st.lists(ELEMENTS, max_size=3).map(tuple),
    text=st.sampled_from(["", "Bitte prüfen", "Cookies"]),
)
IDS = st.integers(1, 4)
WHY = st.just("r")
ACTIONS: st.SearchStrategy[Action] = st.one_of(
    st.builds(Click, element_id=IDS, reason=WHY),
    st.builds(Click, element_id=IDS, reason=WHY),
    st.builds(Click, x=st.just(1), y=st.just(1), reason=WHY),
    st.builds(Type, element_id=IDS, text=st.sampled_from(["", "a"]), reason=WHY),
    st.builds(Select, element_id=IDS, option=st.just("a"), reason=WHY),
    st.builds(Upload, element_id=IDS, file=st.just("a.pdf"), reason=WHY),
    st.builds(Navigate, url=st.just("http://localhost/"), reason=WHY),
    st.builds(Scroll, direction=st.just("down"), reason=WHY),
    st.builds(Wait, ms=st.just(0), reason=WHY),
)
# Which approval is handed in: none, a new one for this step, or one from earlier.
TICKETS = st.sampled_from(["none", "none", "new", "new", "new", "old", "old"])
CHOICES = st.sampled_from(["approve", "approve", "edit", "reject"])
FLAGS = st.fixed_dictionaries(
    dict.fromkeys(["warned", "misplaced", "foreign_account"], st.sampled_from([False, False, True]))
)
STEPS = st.lists(
    st.tuples(ACTIONS, PAGES, TICKETS, CHOICES, FLAGS, st.integers(0, 9)),
    min_size=1,
    max_size=6,
)


@settings(max_examples=CASES, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(pages=st.lists(PAGES, min_size=1, max_size=2), steps=STEPS)
def test_no_risky_step_passes_without_its_own_approval(pages: list[PageState], steps: list) -> None:  # type: ignore[type-arg]
    gate = Gate()
    issued: list[Approval] = []
    spent: set[str] = set()
    for action, other_page, ticket, choice, flags, pick in steps:
        # Pages repeat often, so that an old approval sometimes fits again.
        page = pages[pick % len(pages)] if pick < 8 else other_page
        now = request_for(action, page, "rule")
        approval = None
        if ticket == "new":
            approval = _approval(now, choice)
            issued.append(approval)
        elif ticket == "old" and issued:
            approval = issued[pick % len(issued)]
        decision: Decision | None = None
        needs_approval = False
        try:
            decision = gate.check(
                action,
                page,
                approval,
                warning="orders" if flags["warned"] else "",
                misplaced=flags["misplaced"],
                foreign_account=flags["foreign_account"],
            )
        except ApprovalRequired:
            needs_approval = True
        except Forbidden:
            pass

        if isinstance(action, Scroll | Wait):
            assert decision
            continue
        enters = isinstance(action, Type | Select)
        risky = (
            flags["warned"]
            or classify(action, page).label == "irreversible"
            or (enters and flags["foreign_account"])
        )
        valid = (
            approval is not None
            and approval.answer.choice == "approve"
            and approval.request.payload_hash == now.payload_hash
            and approval.id not in spent
        )
        forbidden = enters and flags["misplaced"]
        assert (decision is not None) == ((valid or not risky) and not forbidden)
        assert needs_approval == (risky and not valid and not forbidden)
        if decision and approval:
            spent.add(approval.id)


def _approval(request: ApprovalRequest, choice: str) -> Approval:
    answer = Answer.model_validate({"choice": choice})
    return Approval(request=request, answer=answer, requested_at=datetime.now(UTC))
