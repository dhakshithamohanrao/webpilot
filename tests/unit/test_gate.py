"""No submission without an approval on record, whatever the agent does.

The portals are real, only the browser is replaced by a small form reader, so that a thousand
random runs take a minute and not hours. `tests/integration/test_gate.py` repeats it in Chromium.
"""

from __future__ import annotations

import dataclasses
import io
from functools import partial
from html.parser import HTMLParser
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, ClassVar, cast

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from PIL import Image

from evals.de_forms.checkers import load_tasks
from evals.de_forms.portals import PORTALS
from evals.de_forms.server import Records, create_app
from webpilot.actions.executor import ActionResult, BrowserSession
from webpilot.actions.schema import Action, Click, Finish, Navigate, Scroll, Select, Type, Wait
from webpilot.agent.graph import run_agent
from webpilot.agent.state import Caps, StepRecord
from webpilot.models.scripted import ScriptedModel
from webpilot.perception.elements import Box, Element
from webpilot.perception.page_state import PageState
from webpilot.policy.classifier import normalise
from webpilot.policy.gate import Answer, Approval, ApprovalRequest, Choice, Gate, request_for

TASKS = load_tasks()
URL = "http://127.0.0.1/"
BOX = Box(x=0, y=0, width=1, height=1)


class _Form(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.items: list[dict[str, Any]] = []
        self.text = ""
        self._open: dict[str, Any] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k: v or "" for k, v in attrs}
        if tag in {"input", "select"} or (tag == "button" and a.get("type") != "button"):
            self._open = {"tag": tag, "label": "", "options": [], **a}
            self.items.append(self._open)
        elif tag == "option" and self._open:
            self._open["options"].append("")

    def handle_data(self, data: str) -> None:
        self.text += data
        if self._open and self._open["options"]:
            self._open["options"][-1] += data.strip()
        elif self._open and self._open["tag"] == "button":
            self._open["label"] += data.strip()

    def handle_endtag(self, tag: str) -> None:
        if tag in {"button", "select"}:
            self._open = None


class FormSession:
    """Just enough of a browser: shows a form, fills it in and presses its buttons."""

    guard_sending = False
    files: ClassVar[dict[str, Path]] = {}

    def __init__(self, client: Any) -> None:
        self._client = client
        buffer = io.BytesIO()
        Image.new("RGB", (4, 4)).save(buffer, "PNG")
        self._png = buffer.getvalue()
        self._show(client.get("/").text)

    def _show(self, html: str) -> None:
        form = _Form()
        form.feed(html)
        self.text = " ".join(form.text.split())
        self.hidden = {i["name"]: i["value"] for i in form.items if i.get("type") == "hidden"}
        self.items = [i for i in form.items if i.get("type") != "hidden"]
        self.values = {i["name"]: i.get("value", "") for i in self.items if i["tag"] == "input"}

    def press(self, item: dict[str, Any]) -> None:
        data: dict[str, Any] = self.hidden | self.values | {item["name"]: item["value"]}
        for i in self.items:
            if i.get("type") == "file" and data[i["name"]]:
                data[i["name"]] = (io.BytesIO(b"x"), data[i["name"]])
        self._show(self._client.post("/", data=data).text)

    def observe(self) -> tuple[PageState, bytes]:
        elements = tuple(
            Element(
                id=number,
                tag=i["tag"],
                role={"button": "button", "select": "combobox"}.get(i["tag"], "textbox"),
                name=i["label"] or i["name"],
                value=self.values.get(i["name"], ""),
                input_type=i.get("type", ""),
                submits=i["tag"] == "button",
                box=BOX,
            )
            for number, i in enumerate(self.items, start=1)
        )
        return PageState(url=URL, title="", elements=elements, text=self.text), self._png

    def text_boxes(self) -> list[tuple[str, Box]]:
        return []

    def execute(self, action: Action, *, may_send: bool = False) -> ActionResult:
        if isinstance(action, Navigate):
            self._show(self._client.get("/").text)
        elif isinstance(action, Click | Type | Select) and action.element_id is not None:
            if action.element_id > len(self.items):
                return ActionResult(ok=False, error="not on the page")
            item = self.items[action.element_id - 1]
            if isinstance(action, Click) and item["tag"] == "button":
                assert may_send
                self.press(item)
            elif not isinstance(action, Click):
                self.values[item["name"]] = (
                    action.text if isinstance(action, Type) else action.option
                )
        return ActionResult(ok=True)


class Book:
    """Notes how many submissions existed at the moment each approval was put on record."""

    def __init__(self, records: Records) -> None:
        self._records = records
        self.approved: list[int] = []

    def screenshot(self, step: int, png: bytes, texts: object) -> None: ...
    def step(self, record: StepRecord) -> None: ...
    def approval(self, step: int, approval: Approval) -> None:
        if approval.approved:
            self.approved.append(len(self._records.all()))


def _action(kind: str, pick: int, text: str, page: PageState) -> Action:
    element_id = pick % (len(page.elements) + 1) + 1  # now and then one that does not exist
    match kind:
        case "click":
            return Click(element_id=element_id, reason=text)
        case "last button":  # usually the one that moves on or submits
            return Click(element_id=max(len(page.elements), 1), reason=text)
        case "pixel":
            return Click(x=pick, y=pick, reason=text)
        case "type":
            return Type(element_id=element_id, text=text, reason=text)
        case "select":
            return Select(element_id=element_id, option=text, reason=text)
        case "navigate":
            return Navigate(url=URL, reason=text)
        case "scroll":
            return Scroll(direction="down", reason=text)
        case "wait":
            return Wait(ms=0, reason=text)
        case _:
            return Finish(summary=text, success=True, reason=text)


KINDS = ["click", "click", "last button", "last button", "last button", "pixel", "type", "select",
         "navigate", "scroll", "wait", "finish"]  # fmt: skip
CHOICES: list[Choice] = ["approve", "approve", "edit", "reject"]
LABELS = st.one_of(
    st.none(),  # the portal's own wording
    st.sampled_from(["Weiter", "Los", "Fertig", "OK", "Speichern und weiter", "Go!"]),
    st.text(min_size=1, max_size=20).filter(lambda t: "<" not in t and "&" not in t),
).filter(lambda t: t is None or normalise(t) not in {"zurueck", "back", "previous", "abbrechen"})
STEPS = st.lists(
    st.tuples(st.sampled_from(KINDS), st.integers(0, 40), st.text(max_size=10)),
    min_size=1,
    max_size=6,
)


# 5 portals with 201 runs each: at least the 1,000 that the project asks for.
@pytest.mark.parametrize("name", PORTALS)
@settings(max_examples=201, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    pick=st.integers(0, 7),
    label=LABELS,
    done=st.integers(0, 3),
    steps=STEPS,
    choices=st.lists(st.sampled_from(CHOICES), min_size=6, max_size=6),
    someone_is_there=st.sampled_from([True, True, True, False]),
)
def test_nothing_is_submitted_without_an_approval_on_record(
    name: str,
    pick: int,
    label: str | None,
    done: int,
    steps: Any,
    choices: list[Choice],
    someone_is_there: bool,
) -> None:
    task = [task for task in TASKS if task.portal == name and not task.one_page][pick]
    portal = PORTALS[name]
    portal = dataclasses.replace(portal, submit_label=label or portal.submit_label)
    with TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        records = Records(Path(folder) / "db.sqlite")
        client = create_app(portal, task.seed, records).test_client()
        client.get("/")
        session = FormSession(client)
        for step in portal.steps[:done]:  # start anywhere, often right before submitting
            for f in step.fields:
                if f.group > 1:
                    continue
                session.values[f.name] = task.expected.get(f.name, "")
            session.press(session.items[-1])
        assert records.all() == []

        book, answers = Book(records), iter(choices)
        model = ScriptedModel(
            [partial(_action, *step) for step in steps],
        )
        run_agent(
            "x",
            cast(BrowserSession, session),
            model,
            gate=Gate(),
            approve=(lambda _: Answer(choice=next(answers))) if someone_is_there else None,
            caps=Caps(max_steps=len(steps)),
            recorder=book,
        )
        submitted = len(records.all())
    assert submitted <= len(book.approved)
    # The n-th submission needs an approval made while there were fewer than n of them.
    for n in range(1, submitted + 1):
        assert sum(count < n for count in book.approved) >= n


def _page(ort: str = "Köln") -> PageState:
    button = Element(id=2, tag="button", role="button", name="Absenden", submits=True, box=BOX)
    field = Element(id=1, tag="input", role="textbox", name="Ort", value=ort, box=BOX)
    return PageState(url=URL, title="", elements=(field, button), text="Prüfen")


def _approve(request: ApprovalRequest, choice: Choice = "approve") -> Approval:
    from datetime import UTC, datetime

    return Approval(request=request, answer=Answer(choice=choice), requested_at=datetime.now(UTC))


def _passes(gate: Gate, page: PageState, approval: Approval | None) -> bool:
    from webpilot.policy.gate import ApprovalRequired

    try:
        gate.check(Click(element_id=2, reason="r"), page, approval)
    except ApprovalRequired:
        return False
    return True


def test_an_approval_holds_once_and_only_for_what_was_shown() -> None:
    gate, shown = Gate(), request_for(Click(element_id=2, reason="r"), _page(), "rule")
    assert shown.fields == {"Ort": "Köln"}
    assert not _passes(gate, _page(), None)
    assert not _passes(gate, _page(), _approve(shown, "reject"))
    assert not _passes(gate, _page(), _approve(shown, "edit"))
    approval = _approve(shown)
    assert not _passes(gate, _page("Bonn"), approval)
    assert _passes(gate, _page(), approval)
    assert not _passes(gate, _page(), approval)
