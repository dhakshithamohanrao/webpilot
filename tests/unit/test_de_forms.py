from __future__ import annotations

from collections import Counter
from pathlib import Path

import pytest
from flask.testing import FlaskClient

from evals.de_forms.checkers import Task, check, load_tasks
from evals.de_forms.fields import date, iban, insurance_number, plz, tax_id
from evals.de_forms.portals import PORTALS
from evals.de_forms.server import SESSION_SECONDS, Look, Records, create_app

TASKS = load_tasks()


def submit(client: FlaskClient, task: Task) -> str:
    client.get("/")
    portal = PORTALS[task.portal]
    for number, step in enumerate(portal.steps, start=1):
        data = {f.name: task.expected.get(f.name, "") for f in step.fields}
        page = client.post("/", data=data | {"_step": str(number), "_action": "next"}).text
        assert 'class="error"' not in page
    assert portal.submit_label in page
    last = {"_step": str(len(portal.steps) + 1), "_action": "submit"}
    return client.post("/", data=last).text


def test_there_are_five_tasks_per_portal() -> None:
    assert Counter(task.portal for task in TASKS) == dict.fromkeys(PORTALS, 5)
    assert len({task.id for task in TASKS}) == len(TASKS)


@pytest.mark.parametrize("task", TASKS, ids=lambda task: task.id)
def test_every_task_can_be_solved(task: Task, tmp_path: Path) -> None:
    records = Records(tmp_path / "db.sqlite")
    app = create_app(PORTALS[task.portal], task.seed, records)
    assert PORTALS[task.portal].done_text in submit(app.test_client(), task)
    assert check(task.expected, records.all()).passed


def test_a_session_ends_after_ten_minutes(tmp_path: Path) -> None:
    now = 0.0
    records = Records(tmp_path / "db.sqlite")
    client = create_app(PORTALS["anmeldung"], 0, records, clock=lambda: now).test_client()
    client.get("/")
    now = SESSION_SECONDS + 1
    assert "abgelaufen" in client.post("/", data={"_step": "1", "_action": "next"}).text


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
