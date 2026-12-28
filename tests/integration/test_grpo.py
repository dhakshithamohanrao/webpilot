"""The training step on a tiny model with random weights. Skipped where the training libraries of
training/requirements.txt are missing. Loads 23 MB from Hugging Face the first time."""

from __future__ import annotations

from pathlib import Path

import pytest

from training.grpo import Learner, Sample
from training.lora_finetune import _LANGUAGE_LAYERS
from training.rollouts import Turn

torch = pytest.importorskip("torch")
peft = pytest.importorskip("peft")
transformers = pytest.importorskip("transformers")

TINY = "trl-internal-testing/tiny-Qwen3VLForConditionalGeneration"
PICTURE = (Path(__file__).parents[1] / "contract" / "blank.png").read_bytes()
GOOD = Turn(system="s", question="q", image=PICTURE, answer='{"kind": "click"}')
BAD = GOOD.model_copy(update={"answer": '{"kind": "finish"}'})
BATCH = [Sample(GOOD, 1.0), Sample(BAD, -1.0)]


@pytest.fixture(scope="module")
def start(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("start")
    torch.manual_seed(0)
    base = transformers.AutoModelForImageTextToText.from_pretrained(TINY, dtype=torch.float32)
    config = peft.LoraConfig(r=8, target_modules=_LANGUAGE_LAYERS, task_type="CAUSAL_LM")
    peft.get_peft_model(base, config).save_pretrained(folder)
    return folder


def test_better_answers_get_more_likely_and_the_first_model_stays(start: Path) -> None:
    learner = Learner(TINY, start, cpu=True, rate=1e-2)
    good, bad = learner.chance(GOOD), learner.chance(BAD)
    assert good == pytest.approx(learner.chance(GOOD, "ref"))
    for _ in range(10):
        learner.learn(BATCH)
    assert learner.chance(GOOD) > good
    assert learner.chance(BAD) < bad
    assert learner.chance(GOOD, "ref") == pytest.approx(good)


def test_the_penalty_keeps_it_close(start: Path) -> None:
    free, held = (Learner(TINY, start, cpu=True, rate=1e-2, beta=beta) for beta in (0.0, 20.0))
    for _ in range(10):
        far, near = free.learn(BATCH)["kl"], held.learn(BATCH)["kl"]
    assert 0 < near < far / 2


def test_training_can_go_on_after_a_stop(start: Path, tmp_path: Path) -> None:
    learner = Learner(TINY, start, cpu=True, rate=1e-2)
    learner.learn(BATCH)
    learner.save(tmp_path)
    again = Learner(TINY, tmp_path, reference=start, cpu=True, rate=1e-2)
    again.restore(tmp_path)
    assert again.chance(GOOD, "ref") == pytest.approx(learner.chance(GOOD, "ref"))
    learner.learn(BATCH)
    again.learn(BATCH)
    assert again.chance(GOOD) == pytest.approx(learner.chance(GOOD), abs=1e-3)
