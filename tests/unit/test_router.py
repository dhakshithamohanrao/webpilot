from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from evals.answer_key import AnswerKey
from evals.de_forms.checkers import load_tasks
from webpilot.actions.schema import Action, Click, Finish, Type
from webpilot.models.base import ModelError, Proposal, Signals, Usage, Verdict
from webpilot.models.choose import choose_model
from webpilot.models.open_vlm import OpenVLM
from webpilot.models.router import Example, Learned, Router, by_rules, train
from webpilot.perception.elements import Box, Element
from webpilot.perception.page_state import PageState

BOX = Box(x=0, y=0, width=9, height=9)
EASY = Signals(new_page=False, elements=5, error=False)
TYPE = Type(element_id=1, text="a", reason="r")


def page(*buttons: str, errors: tuple[str, ...] = ()) -> PageState:
    field = Element(id=1, tag="input", role="textbox", name="Ort", box=BOX)
    pressable = [
        Element(id=n, tag="button", role="button", name=name, submits=True, box=BOX)
        for n, name in enumerate(buttons, 2)
    ]
    return PageState(
        url="http://localhost/", title="t", elements=(field, *pressable), errors=errors
    )


class Fake:
    def __init__(self, name: str, action: Action, sure: float | None = None) -> None:
        self.name, self.asked, self.checked = name, 0, 0
        self._action, self._sure = action, sure

    def propose_action(self, *_: object, **__: object) -> tuple[Proposal, Usage]:
        self.asked += 1
        return Proposal(plan=[], action=self._action).rated(self._sure), Usage(cost_usd=1)

    def check(self, *_: object, **__: object) -> tuple[Verdict, Usage]:
        self.checked += 1
        return Verdict(ok=True, explanation=""), Usage()


def never(_: Signals) -> str:
    return ""


@pytest.mark.parametrize(
    ("changes", "large"),
    [
        ({}, False),
        ({"new_page": True}, True),
        ({"error": True}, True),
        ({"elements": 31}, True),
        ({"confidence": 0.5}, True),
        ({"confidence": 0.9}, False),
    ],
)
def test_the_fixed_rules(changes: dict[str, object], large: bool) -> None:
    assert bool(by_rules(EASY.model_copy(update=changes))) == large


@pytest.mark.parametrize("label", ["Absenden", "Jetzt kaufen", "Los geht's"])
def test_an_irreversible_step_always_comes_from_the_large_model(label: str) -> None:
    small = Fake("small", Click(element_id=2, reason="r"), 1.0)
    large = Fake("large", Click(element_id=2, reason="r"))
    router = Router(small, large, never)  # even if the chooser never wants the large one
    proposal, usage = router.propose_action("g", page(label), b"", [], timeout_s=1)
    assert proposal.route
    assert proposal.route.model == "large"
    assert usage.cost_usd == 2  # both were asked


def test_only_the_large_model_says_that_it_is_finished_and_checks() -> None:
    small, large = Fake("small", Finish(summary="", success=True, reason="r")), Fake("large", TYPE)
    router = Router(small, large, never)
    proposal, _ = router.propose_action("g", page(), b"", [], timeout_s=1)
    assert proposal.action == TYPE
    router.check("x", page(), b"", timeout_s=1)
    assert (small.checked, large.checked) == (0, 1)


def test_easy_steps_go_to_the_small_model_and_a_failed_one_to_the_large() -> None:
    small, large = Fake("small", TYPE), Fake("large", TYPE)
    router = Router(small, large)
    for history in ([], ["1. type -> ok: done"], ["1. type -> ok: done", "2. type -> failed: x"]):
        router.propose_action("g", page("Weiter"), b"", history, timeout_s=1)
    assert (small.asked, large.asked) == (1, 2)  # new page, easy, failed
    router.propose_action("g", page("Weiter", errors=("Falsch",)), b"", [], timeout_s=1)
    assert (small.asked, large.asked) == (1, 3)


def test_a_small_model_that_gives_no_answer_is_replaced_and_paid() -> None:
    class Broken(Fake):
        def propose_action(self, *_: object, **__: object) -> tuple[Proposal, Usage]:
            raise ModelError("no", Usage(cost_usd=3))

    router = Router(Broken("small", TYPE), Fake("large", TYPE), never)
    proposal, usage = router.propose_action("g", page(), b"", [], timeout_s=1)
    assert proposal.route
    assert "no usable answer" in proposal.route.why
    assert usage.cost_usd == 4


def test_training_finds_out_what_makes_steps_go_wrong(tmp_path: Path) -> None:
    hard = EASY.model_copy(update={"confidence": 0.4})
    sure = EASY.model_copy(update={"confidence": 0.99})
    examples = [Example(signals=hard, wrong=n % 5 != 0) for n in range(100)]
    examples += [Example(signals=sure, wrong=n % 50 == 0) for n in range(100)]
    router = train(examples)
    assert router(hard)
    assert not router(sure)
    path = tmp_path / "router.json"
    path.write_text(router.model_dump_json(), encoding="utf-8")
    assert Learned.load(path) == router
    with pytest.raises(ValueError, match="training needs"):
        train(examples[1:4])


def test_two_models_from_the_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("GEMINI_API_KEY", "ANTHROPIC_API_KEY", "WEBPILOT_OPEN_URL", "WEBPILOT_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("WEBPILOT_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    monkeypatch.setenv("WEBPILOT_ROUTER", "rules")
    with pytest.raises(ValueError, match="needs a small model"):
        choose_model()
    monkeypatch.setenv("WEBPILOT_OPEN_URL", "http://localhost:8000/v1")
    monkeypatch.setenv("WEBPILOT_GPU_USD_PER_HOUR", "0")
    router = choose_model()
    assert isinstance(router, Router)
    assert router.name.startswith("Qwen")
    monkeypatch.setenv("WEBPILOT_PROVIDER", "open")
    with pytest.raises(ValueError, match="needs a large model"):
        choose_model()


def test_the_open_model_says_how_sure_it_was() -> None:
    tokens = [('{"plan":[],"action":{"reason":"', -0.1), ("hm", -5.0), ('","kind":"click",', -0.01),
              ('"element_id":null,"x":', 0.0), ("5", -0.5), (',"y":6}}', 0.0)]  # fmt: skip
    answer = {
        "choices": [
            {
                "message": {"content": "".join(text for text, _ in tokens)},
                "finish_reason": "stop",
                "logprobs": {"content": [{"token": t, "logprob": p} for t, p in tokens]},
            }
        ]
    }
    model = OpenVLM(
        "qwen", url="http://localhost/v1", usd_per_hour=0, rate_answers=True,
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=answer)),
    )  # fmt: skip
    proposal, _ = model.propose_action("g", page(), b"", [], timeout_s=1)
    assert proposal.confidence == pytest.approx(0.6065, abs=1e-3)  # the unsure "5", not the "hm"


def test_the_answer_key_accepts_any_order_but_no_wrong_value() -> None:
    task = next(t for t in load_tasks() if t.id == "anmeldung_02")
    key = AnswerKey(task)
    portal = task.make_portal()
    fields = [f for f in portal.steps[1].fields if f.kind == "text"]
    names = [key.label(f) for f in fields]
    state = PageState(
        url="http://localhost/", title="", text="",
        elements=tuple(
            Element(id=n, tag="input", role="textbox", name=name, box=BOX)
            for n, name in enumerate(names, 1)
        ),
    )  # fmt: skip
    for n, field in enumerate(fields, 1):
        assert key.right(Type(element_id=n, text=task.expected[field.name], reason="r"), state)
    assert not key.right(Type(element_id=1, text="Quatsch", reason="r"), state)
    assert not key.right(Finish(summary="", success=True, reason="r"), state)
