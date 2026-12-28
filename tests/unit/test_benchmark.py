"""Version 2 of the practice forms: the frozen tasks, the runner and the exam server."""

from __future__ import annotations

import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path
from unittest.mock import ANY

import pytest
from flask.testing import FlaskClient

from evals.de_forms import baseline, run
from evals.de_forms.checkers import (
    DEVELOPMENT,
    TASKS_V2,
    UPLOAD_FOLDER,
    Task,
    benchmark,
    check,
    load_tasks,
)
from evals.de_forms.fields import iban, tax_id
from evals.de_forms.generate import public_tasks
from evals.de_forms.hidden import Exam, create_app
from evals.de_forms.portals import PORTALS
from evals.de_forms.server import Records, serve
from evals.de_forms.server import create_app as create_site
from tests.unit.test_de_forms import submit
from training.rl_env import training_tasks

NEW = public_tasks()
SECRET = "only-used-in-this-test-0123456789"  # noqa: S105
HEAD = {"Authorization": "Bearer t"}


def test_version_two_is_frozen() -> None:
    """A change of a single letter would make old and new scores incomparable. If this fails,
    the change needs a new version, not a new number here."""
    digest = hashlib.sha256()
    for path in [*sorted((TASKS_V2.parent / "tasks").glob("*.yaml")), TASKS_V2]:
        digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
    assert digest.hexdigest()[:16] == "32fa03d2b7779a12"


def test_the_file_holds_what_the_generator_makes() -> None:
    assert benchmark()[-140:] == NEW


def test_two_hundred_tasks_on_eight_websites() -> None:
    tasks = benchmark()
    assert Counter(task.portal for task in tasks) == dict.fromkeys(PORTALS, 25)
    assert len({task.id for task in tasks}) == len({task.goal for task in tasks}) == 200
    assert (len(benchmark("development")), len(benchmark("test"))) == (48, 152)


def test_training_never_sees_a_test_task() -> None:
    test = {task.id for task in benchmark("test")}
    assert not test & {task.id for task in training_tasks()}
    assert {task.portal for task in training_tasks()} == set(DEVELOPMENT)


@pytest.mark.parametrize("task", NEW, ids=lambda task: task.id)
def test_every_new_task_can_be_solved(task: Task, tmp_path: Path) -> None:
    records = Records(tmp_path / "db.sqlite")
    app = create_site(task.make_portal(), task.seed, records)
    assert PORTALS[task.portal].done_text in submit(app.test_client(), task)
    assert check(task.expected, records.all()).passed
    assert all(path.is_file() for path in task.paths())


def _shown(value: str, goal: str) -> bool:
    """Is this value written in the goal, in any of the usual forms?"""
    if re.fullmatch(r"\d\d\.\d\d\.\d{4}", value):
        day, _, year = value.split(".")
        return value in goal or re.search(rf"\b{int(day)}\.? \w+ {year}", goal) is not None
    return value in goal or value in re.sub(r"(?<=\d)[., ](?=\d)", "", goal).replace(" ", "")


@pytest.mark.parametrize("task", NEW, ids=lambda task: task.id)
def test_the_goal_says_everything_that_the_profile_does_not(task: Task) -> None:
    own = {value.replace(" ", "") for value in task.profile.values()}
    own.add(f"{task.profile['vorname']}{task.profile['nachname']}".replace(" ", ""))
    missing = {
        name
        for name, value in task.expected.items()
        if value
        and not PORTALS[task.portal].field(name).options
        and value.replace(" ", "") not in own
        and not _shown(value, task.goal)
        and not _shown(value.replace(" ", ""), task.goal.replace(" ", ""))
    }
    files = {"bescheinigung", "beleg"}
    to_work_out = (
        {"kilometer", "miete", "einkommen", "kuendigung"} if task.difficulty == "hard" else set()
    )
    assert missing <= files | to_work_out, task.goal


def test_the_made_up_people_have_valid_numbers_that_belong_to_nobody() -> None:
    for task in NEW:
        assert iban(task.profile["iban"].replace(" ", "")) is None
        assert task.profile["iban"].replace(" ", "")[4] == "9"  # real bank codes: 1 to 8
        assert tax_id(task.profile["steuer_id"]) is None
        assert task.profile["email"].endswith("@example.org")


def test_a_theft_needs_a_police_report() -> None:
    values = {"schadenart": "Fahrraddiebstahl", "polizei": "Nein"}
    rule = PORTALS["hausrat"].steps[1].check
    assert rule is not None
    assert rule(values) == ("polizei", ANY)
    assert rule(values | {"polizei": "Ja"}) is None


# --- the runner ------------------------------------------------------------------------------


def test_the_runner_scores_a_program_and_goes_on_where_it_stopped(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "r.jsonl"
    agent = tmp_path / "agent.py"
    agent.write_text(
        "import json, sys\n"
        "task = json.load(open(sys.argv[-1], encoding='utf-8'))\n"
        "assert set(task) == {'url', 'goal', 'profile', 'files'}\n"
        "print('hello')\n"
        "print(json.dumps({'steps': 3, 'cost_usd': 0.5, 'passed': True}))\n",
        encoding="utf-8",
    )
    args = ["--out", str(out), "--only", "hausrat_01", "bafoeg_01", "--", sys.executable]
    assert run.main([*args, str(agent)]) == 0
    lines = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert [(x["task"], x["passed"], x["steps"], x["cost_usd"]) for x in lines] == [
        ("bafoeg_01", False, 3, 0.5),
        ("hausrat_01", False, 3, 0.5),
    ]
    run.main([*args, str(agent)])
    assert "0 of 0 passed" in capsys.readouterr().out


def test_a_hanging_or_crashing_agent_only_fails_its_try(tmp_path: Path) -> None:
    task = NEW[0]
    hangs = [sys.executable, "-c", "import time; time.sleep(60)"]
    assert run.run_try(task, 0, hangs, timeout=1).status == "out of time"
    crashes = [sys.executable, "-c", "raise SystemExit(3)"]
    assert run.run_try(task, 0, crashes, timeout=30).status == "exit code 3"


@pytest.mark.parametrize("portal", PORTALS)
def test_the_baseline_sends_every_form_but_gets_none_right(portal: str, tmp_path: Path) -> None:
    task = next(t for t in benchmark("test") if t.portal == portal)
    with serve(task.make_portal(), task.seed, tmp_path / "db.sqlite") as (url, records):
        baseline.fill_in(url, task.profile, [str(path) for path in task.paths()])
    found = check(task.expected, records.all())
    assert (found.submissions, found.passed) == (1, False)
    assert found.field_accuracy > 0


# --- the exam server -------------------------------------------------------------------------


@pytest.fixture
def exam(tmp_path: Path) -> Exam:
    return Exam(SECRET, tmp_path, per_site=1)


@pytest.fixture
def client(exam: Exam, tmp_path: Path) -> FlaskClient:
    return create_app(exam, "t", tmp_path / "exam.jsonl").test_client()


def test_the_exam_never_shows_an_answer(exam: Exam, client: FlaskClient) -> None:
    assert client.get("/tasks").status_code == 401
    shown = client.get("/tasks", headers=HEAD).get_json()
    assert len(shown) == 8
    assert all(set(task) == {"id", "goal", "profile", "files"} for task in shown)
    assert not {t.goal for t in exam.tasks.values()} & {t.goal for t in benchmark()}
    first = next(iter(exam.tasks))
    client.post(f"/tasks/{first}/start", headers=HEAD)
    reply = client.post(f"/tasks/{first}/finish", headers=HEAD).get_json()
    assert reply == {"finished": 1, "of": 8}


def test_the_exam_counts_what_was_stored(exam: Exam, client: FlaskClient, tmp_path: Path) -> None:
    right, wrong, *_ = exam.tasks
    for name in (right, wrong):
        assert client.post(f"/tasks/{name}/start", headers=HEAD).status_code == 200
    exam._open[right].records.add(exam.tasks[right].expected)
    client.post(f"/tasks/{right}/finish", headers=HEAD)
    assert client.post(f"/tasks/{right}/start", headers=HEAD).status_code == 409  # only once
    assert client.post(f"/tasks/{right}/finish", headers=HEAD).status_code == 409
    assert client.post("/close", headers=HEAD).get_json() == {"passed": 1, "tasks": 8}
    assert client.post("/close", headers=HEAD).get_json() == {"passed": 1, "tasks": 8}
    assert client.post(f"/tasks/{wrong}/start", headers=HEAD).status_code == 409
    assert len((tmp_path / "exam.jsonl").read_text(encoding="utf-8").splitlines()) == 8


def test_the_exam_only_hands_out_its_own_files(client: FlaskClient) -> None:
    assert client.get("/files/rechnungen.pdf", headers=HEAD).status_code == 200
    assert client.get("/files/..%2Fchecker.py", headers=HEAD).status_code == 404
    assert (UPLOAD_FOLDER / "rechnungen.pdf").is_file()
    assert client.post("/tasks/none/start", headers=HEAD).status_code == 404


def test_another_secret_makes_other_tasks_and_a_short_one_is_refused(tmp_path: Path) -> None:
    a, b = (Exam(SECRET + end, tmp_path, per_site=1).tasks for end in "ab")
    assert all(a[name].goal != b[name].goal for name in a)
    with pytest.raises(ValueError, match="at least"):
        Exam("short", tmp_path)


def test_the_first_sixty_are_unchanged() -> None:
    assert {task.id for task in load_tasks()} <= {task.id for task in benchmark()}
