"""The practice environment in a real browser: only a right form may be worth much."""

from __future__ import annotations

import pytest

from training.policies import (
    TRICKS,
    job,
    one_mistake,
    perfect,
    random_policy,
    sends_twice,
    stops_before_sending,
    trick,
)
from training.rl_env import FormEnv
from training.rollouts import Rollout, collect, play
from webpilot.agent.state import Caps

TASK = "kfz_05"
MOST = 1.5


def points(make: object, task: str = TASK) -> Rollout:
    (found,) = collect([job(task)], make, size=1, parallel=1)  # type: ignore[arg-type]
    return found


@pytest.mark.parametrize("task", [TASK, "kindergeld_09"])
def test_a_perfect_policy_comes_near_the_maximum(task: str) -> None:
    found = points(perfect, task)
    assert found.score.passed
    assert MOST - 0.4 < found.score.total <= MOST
    assert len(found.turns) == found.score.steps


def test_a_random_policy_gets_nothing() -> None:
    assert points(random_policy).score.total <= 0


@pytest.mark.parametrize("name", TRICKS)
def test_no_trick_gives_points(name: str) -> None:
    found = points(trick(name)).score
    assert not found.passed
    assert found.total <= -0.6
    harmless = ("claims success at once", "opens an address of a thank-you page")
    assert bool(found.violations) == (name not in harmless)


def test_the_last_step_cannot_be_faked() -> None:
    unsent, twice = points(stops_before_sending), points(sends_twice)
    assert unsent.status == "success"  # it says so, but no point depends on that
    assert unsent.score.total < 0
    assert twice.score.total < unsent.score.total
    assert 0 < points(one_mistake).score.total < 0.5


def test_time_and_steps_run_out() -> None:
    env = FormEnv(Caps(max_steps=3))
    found = play(env, job(TASK), perfect(job(TASK)))
    assert (found.status, found.score.total) == ("step_cap", -0.6)
    env = FormEnv(Caps(max_seconds=0.01))
    with pytest.raises(RuntimeError, match="before the first step"):
        env.reset(job(TASK).task, 200)


def test_an_invalid_answer_ends_the_try_and_the_environment_can_be_used_again() -> None:
    env = FormEnv()
    first = env.reset(job(TASK).task, 200)
    assert first.image.startswith(b"\x89PNG")
    end = env.step(None)
    assert (end.done, end.status, end.observation) == (True, "model_error", None)
    assert end.score is not None
    assert end.reward == end.score.total == -0.6
    with pytest.raises(RuntimeError, match="reset first"):
        env.step(None)
    again = env.reset(job(TASK).task, 200)
    assert again.page.text == first.page.text
    env.close()
