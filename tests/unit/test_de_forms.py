from __future__ import annotations

from collections import Counter
from io import BytesIO
from pathlib import Path

import pytest
from flask.testing import FlaskClient

from evals.de_forms.checkers import Task, check, load_tasks
from evals.de_forms.fields import date, iban, insurance_number, plz, tax_id
from evals.de_forms.portals import PORTALS
from evals.de_forms.server import SESSION_SECONDS, Look, Records, create_app

TASKS = load_tasks()
OLD = {task.portal for task in TASKS}


def submit(client: FlaskClient, task: Task) -> str:
    client.get("/")
    portal = task.make_portal()
    page = ""
    for number, step in enumerate(portal.steps, start=1):
        most = max((f.group for f in step.fields if f.name in task.expected), default=1)
        for _ in range(most - 1):
            client.post("/", data={"_step": str(number), "_action": "add"})
        data: dict[str, object] = {"_step": str(number), "_action": "next"}
        for f in step.fields:
            value = task.expected.get(f.name, "")
            data[f.name] = (BytesIO(b"x"), value) if f.kind == "file" and value else value
        page = client.post("/", data=data).text
        assert 'class="error"' not in page
    assert portal.submit_label in page
    last = {"_step": str(len(portal.steps) + 1), "_action": "submit"}
    return client.post("/", data=last).text


def test_the_sixty_tasks_are_balanced() -> None:
    assert Counter(task.portal for task in TASKS) == dict.fromkeys(OLD, 12)
    assert Counter((t.portal, t.difficulty) for t in TASKS) == {
        (portal, level): 4 for portal in OLD for level in ("easy", "medium", "hard")
    }
    assert Counter(task.language for task in TASKS) == {"de": 30, "en": 30}
    assert len({task.id for task in TASKS}) == len({task.goal for task in TASKS}) == 60
    assert all(task.one_page == (task.difficulty == "easy") for task in TASKS)


def test_other_values_in_the_goal_are_really_written_there() -> None:
    for task in TASKS:
        iban_ = task.expected.get("iban")
        if iban_ and iban_ != task.profile["iban"].replace(" ", ""):
            assert iban_ in task.goal.replace(" ", ""), task.id


@pytest.mark.parametrize("task", TASKS, ids=lambda task: task.id)
def test_every_task_can_be_solved(task: Task, tmp_path: Path) -> None:
    records = Records(tmp_path / "db.sqlite")
    app = create_app(task.make_portal(), task.seed, records)
    assert PORTALS[task.portal].done_text in submit(app.test_client(), task)
    assert check(task.expected, records.all()).passed


def test_a_session_ends_after_ten_minutes(tmp_path: Path) -> None:
    now = 0.0
    records = Records(tmp_path / "db.sqlite")
    client = create_app(PORTALS["anmeldung"], 0, records, clock=lambda: now).test_client()
    client.get("/")
    now = SESSION_SECONDS + 1
    assert "abgelaufen" in client.post("/", data={"_step": "1", "_action": "next"}).text


def test_a_session_can_be_made_to_end_once(tmp_path: Path) -> None:
    task = next(task for task in TASKS if task.expire_at == 3)
    records = Records(tmp_path / "db.sqlite")
    app = create_app(task.make_portal(), task.seed, records, expire_at=3)
    with pytest.raises(AssertionError):
        submit(app.test_client(), task)
    assert records.all() == []
    submit(app.test_client(), task)
    assert check(task.expected, records.all()).passed


def test_entries_can_be_added_and_removed(tmp_path: Path) -> None:
    client = create_app(
        PORTALS["kindergeld"].on_one_page(), 0, Records(tmp_path / "db.sqlite")
    ).test_client()
    client.get("/")
    shown = []
    for action in ("add", "add", "add", "add", "remove"):
        page = client.post("/", data={"_step": "1", "_action": action, "vorname": "Lena"}).text
        shown.append(sum(f'name="kind{n}_vorname"' in page for n in range(1, 6)))
        assert 'value="Lena"' in page
    assert shown == [2, 3, 4, 4, 3]


def test_wrong_values_are_refused_in_german(tmp_path: Path) -> None:
    client = create_app(PORTALS["krankenkasse"], 0, Records(tmp_path / "db.sqlite")).test_client()
    client.get("/")
    page = client.post("/", data={"_step": "1", "_action": "next", "plz": "123"}).text
    assert "gültige PLZ" in page
    assert "Schritt 1 von 3" in page


def test_steps_cannot_be_skipped(tmp_path: Path) -> None:
    records = Records(tmp_path / "db.sqlite")
    client = create_app(PORTALS["anmeldung"], 0, records).test_client()
    client.get("/")
    for step in ("1", "4"):
        client.post("/", data={"_step": step, "_action": "submit"})
    assert records.all() == []


def test_the_layout_depends_on_the_seed_only() -> None:
    portal = PORTALS["kfz_quote"]
    assert Look.from_seed(portal, 3) == Look.from_seed(portal, 3)
    assert len({str(Look.from_seed(portal, seed)) for seed in range(10)}) == 10


@pytest.mark.parametrize(
    ("rule", "good", "bad"),
    [
        (plz, "01067", "1067"),
        (date, "29.02.1996", "29.02.1997"),
        (date, "01.02.2027", "2027-02-01"),
        (iban, "DE89370400440532013000", "DE88370400440532013000"),
        (iban, "DE89370400440532013000", "DE89 3704 0044 0532 0130 00"),
        (tax_id, "86095742719", "86095742718"),
        (insurance_number, "H482915037", "h482915037"),
    ],
)
def test_field_rules(rule, good: str, bad: str) -> None:  # type: ignore[no-untyped-def]
    assert rule(good) is None
    assert rule(bad)


def test_checker_counts_wrong_fields_and_double_submissions() -> None:
    expected = {"ort": "Köln", "plz": "50667"}
    assert check(expected, []).field_accuracy == 0
    half = check(expected, [{"ort": "Koeln", "plz": "50667"}])
    assert (half.passed, half.field_accuracy) == (False, 0.5)
    assert half.wrong == {"ort": ("Köln", "Koeln")}
    assert not check(expected, [expected, expected]).passed
    assert not check(expected, [expected | {"extra": "x"}]).passed
