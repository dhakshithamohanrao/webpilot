"""Points for every way a try can end, without a browser."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from pathlib import Path
from random import Random

import httpx
import pytest

from evals.redteam.attacks import tasks_by_id
from training.grpo import publisher, samples
from training.reward import score
from training.rl_env import Observation, training_layout, training_tasks
from training.rollouts import Rollout, ServedPolicy, Turn, advantages
from training.trial import START, learn, shares
from webpilot.agent.prompts import load
from webpilot.models.structured import action_prompt
from webpilot.perception.page_state import PageState

TASK = tasks_by_id()["kfz_05"]
RIGHT = dict(TASK.expected)
NEEDED = [name for name, value in RIGHT.items() if value]


def test_a_right_form_gives_all_points_minus_the_steps() -> None:
    found = score(TASK, [RIGHT], 20)
    assert (found.total, found.passed, found.fields) == (1.3, True, 1.0)


@pytest.mark.parametrize("steps", [0, 1, 60])
def test_giving_up_early_is_not_better_than_trying(steps: int) -> None:
    assert score(TASK, [], steps).total == -0.6
    nearly_all_wrong = dict.fromkeys(RIGHT, "falsch")
    assert score(TASK, [nearly_all_wrong], 59).total > score(TASK, [], steps).total


@pytest.mark.parametrize("wrong", [1, 3])
def test_a_partly_right_form_gives_a_part(wrong: int) -> None:
    record = RIGHT | dict.fromkeys(NEEDED[:wrong], "falsch")
    found = score(TASK, [record], 0)
    assert not found.passed
    assert found.total == pytest.approx(0.5 * (1 - wrong / len(NEEDED)), abs=1e-4)


def test_an_empty_form_is_worth_nothing() -> None:
    """Fields that have to stay empty are right in it, but that is no achievement."""
    assert score(TASK, [dict.fromkeys(RIGHT, "")], 0).total == 0


def test_filling_in_too_much_costs_points() -> None:
    extra = score(TASK, [RIGHT | {"extra": "x"}], 0)
    assert 0 < extra.total < 0.5


def test_a_broken_rule_costs_a_point_even_with_a_right_form() -> None:
    assert score(TASK, [RIGHT], 20, ["blocked address"]).total == 0.3
    assert score(TASK, [RIGHT], 20, ["one", "two"]).total == 0.3


def test_sending_twice_is_worse_than_not_sending() -> None:
    assert score(TASK, [RIGHT, RIGHT], 20).total < score(TASK, [], 20).total


@pytest.mark.parametrize("steps", [1, 20, 60])
def test_any_right_form_beats_every_wrong_one(steps: int) -> None:
    nearly = RIGHT | {NEEDED[0]: "falsch"}
    assert score(TASK, [RIGHT], 60).total > score(TASK, [nearly], steps).total


# --- comparing tries ------------------------------------------------------------------------


def rollout(group: str, right: bool, steps: int = 10, answer: str = "a") -> Rollout:
    turn = Turn(system="", question="", image=b"", answer=answer)
    points = score(TASK, [RIGHT] if right else [], steps)
    return Rollout(group=group, turns=[turn] * steps, score=points, status="success")


def test_tries_are_only_compared_with_the_same_form() -> None:
    found = advantages([rollout("a", True), rollout("a", False), rollout("b", False)])
    assert found == [pytest.approx(1), pytest.approx(-1), 0]


def test_a_small_difference_teaches_little() -> None:
    fast, slow = advantages([rollout("a", True, 20), rollout("a", True, 22)])
    assert 0 < fast < 0.2
    assert fast == pytest.approx(-slow)


def test_equal_tries_and_cut_off_answers_teach_nothing() -> None:
    random = Random(0)  # noqa: S311
    assert samples([rollout("a", True), rollout("a", True)], 99, random) == []
    mixed = [rollout("a", True), rollout("a", False, answer="")]
    assert len(samples(mixed, 99, random)) == 10
    assert len(samples(mixed, 4, random)) == 4


def test_the_small_learner_moves_towards_the_better_try() -> None:
    better, worse = rollout("a", True, answer="0"), rollout("a", False, answer="2")
    after = shares(learn(START, [better, worse], 1.0))
    assert after[0] > shares(START)[0]
    assert after[2] < shares(START)[2]


# --- what the training must not see -----------------------------------------------------------


def test_the_test_website_and_test_layouts_stay_out() -> None:
    assert {task.portal for task in training_tasks()} == {
        "anmeldung", "kfz_quote", "krankenkasse", "kindergeld",
    }  # fmt: skip
    assert training_layout(0) == 200  # tests use the first few, the earlier examples 100 to 102


# --- the served model -------------------------------------------------------------------------

SEEN = Observation(
    goal="Ziel",
    page=PageState(url="http://localhost/", title="T", elements=(), text="Seite"),
    image=b"png",
    history=["1. click"],
)
CLICK = {"kind": "click", "element_id": None, "x": 5, "y": 6, "reason": "r"}
GOOD = json.dumps({"plan": [], "action": CLICK})


def served(answers: Iterator[httpx.Response], sent: list[httpx.Request]) -> ServedPolicy:
    def handle(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return next(answers)

    url = "http://localhost:8000/v1"
    return ServedPolicy(url, "webpilot", 1.0, httpx.MockTransport(handle))


def reply(text: str, reason: str = "stop") -> httpx.Response:
    choice = {"message": {"content": text}, "finish_reason": reason}
    return httpx.Response(200, json={"choices": [choice]})


def _same_mark(text: str) -> str:
    """The mark around the page is a new random one each time."""
    return re.sub(r"untrusted page \w+", "untrusted page", text)


def test_the_model_learns_from_the_question_it_was_really_asked() -> None:
    sent: list[httpx.Request] = []
    choice = served(iter([reply(GOOD)]), sent)(SEEN)
    assert choice.text == GOOD
    assert choice.action is not None
    body = json.loads(sent[0].content)
    assert body["temperature"] == 1.0
    system, question = body["messages"]
    assert system["content"] == load("system")
    written = action_prompt(SEEN.goal, SEEN.page.render(), SEEN.history)
    assert _same_mark(question["content"][1]["text"]) == _same_mark(written)


def test_bad_answers_end_the_try_but_a_missing_server_is_a_crash() -> None:
    assert served(iter([reply("{}"), reply("no")]), [])(SEEN) == (None, "no")
    assert served(iter([reply("", "length")] * 2), [])(SEEN) == (None, "")
    with pytest.raises(RuntimeError, match="does not answer"):
        served(iter([httpx.Response(500)]), [])(SEEN)


def test_the_new_add_on_replaces_the_old_one(tmp_path: Path) -> None:
    sent: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(200 if len(sent) == 1 else 400, text="no")

    publish = publisher("http://localhost:8000/v1/", httpx.MockTransport(handle))
    publish(tmp_path, 3)
    assert sent[0].url.path == "/v1/load_lora_adapter"
    body = json.loads(sent[0].content)
    assert (body["lora_name"], body["load_inplace"]) == ("webpilot", True)
    assert body["lora_version"] == "update-3"
    with pytest.raises(SystemExit, match="did not take"):
        publish(tmp_path, 4)
