"""The adapter for the self-hosted model against a fake server: no GPU, no cost."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from webpilot.models import open_vlm
from webpilot.models.base import ModelError
from webpilot.models.choose import choose_model, provider
from webpilot.models.open_vlm import OpenVLM
from webpilot.models.structured import Sees
from webpilot.perception.page_state import PageState

PAGE = PageState(url="http://localhost/", title="Formular", elements=(), text="Seitentext")
CLICK = {"kind": "click", "element_id": None, "x": 5, "y": 6, "reason": "r"}
GOOD = json.dumps({"plan": ["a"], "action": CLICK})


def reply(text: str, reason: str = "stop") -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"content": text}, "finish_reason": reason}],
            "usage": {"prompt_tokens": 1000, "completion_tokens": 100},
        },
    )


def model_with(
    *replies: httpx.Response | Exception, url: str = "http://localhost:8000/v1"
) -> tuple[OpenVLM, list[httpx.Request]]:
    sent: list[httpx.Request] = []
    queue = list(replies)

    def handle(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        answer = queue.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    transport = httpx.MockTransport(handle)
    return OpenVLM("qwen", url=url, usd_per_hour=3600, transport=transport), sent


def propose(model: OpenVLM) -> Any:
    return model.propose_action("Ziel", PAGE, b"png", [], timeout_s=30)


def test_an_answer_costs_the_time_it_took(monkeypatch: pytest.MonkeyPatch) -> None:
    ticks = iter([10.0, 12.5])
    monkeypatch.setattr("webpilot.models.open_vlm.time.monotonic", lambda: next(ticks))
    monkeypatch.setenv("WEBPILOT_OPEN_KEY", "secret")
    model, sent = model_with(reply(GOOD))
    proposal, usage = propose(model)
    assert (proposal.action.x, proposal.action.y) == (5, 6)
    assert (usage.input_tokens, usage.cost_usd) == (1000, pytest.approx(2.5))  # one USD a second
    assert str(sent[0].url) == "http://localhost:8000/v1/chat/completions"
    assert sent[0].headers["authorization"] == "Bearer secret"
    assert json.loads(sent[0].content)["response_format"]["json_schema"]["strict"] is True


def test_an_answer_that_was_cut_off_is_asked_again() -> None:
    model, sent = model_with(reply("{", "length"), reply(GOOD))
    _, usage = propose(model)
    assert (len(sent), usage.input_tokens) == (2, 2000)


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        (httpx.Response(401, text="Unauthorized"), "answered 401"),
        (httpx.Response(200, text="<html>"), "unreadable"),
        (httpx.Response(200, json={"choices": []}), "unreadable"),
        (httpx.ConnectError("refused"), "could not reach"),
        (httpx.ReadTimeout("slow"), "too long"),
    ],
)
def test_failures_become_model_errors(answer: httpx.Response | Exception, message: str) -> None:
    with pytest.raises(ModelError, match=message):
        propose(model_with(answer)[0])


@pytest.mark.parametrize(
    ("sees", "picture", "words"),
    [("both", True, True), ("image", True, False), ("text", False, True)],
)
def test_parts_of_the_page_can_be_left_out(sees: Sees, picture: bool, words: bool) -> None:
    model, sent = model_with(reply(GOOD))
    model.sees = sees
    propose(model)
    said = sent[0].content.decode()
    assert ("image_url" in said, "Seitentext" in said) == (picture, words)


@pytest.mark.parametrize("url", ["http://203.0.113.5:8000/v1", "http://localhost.evil.test/v1", ""])
def test_pages_are_never_sent_unencrypted_over_a_network(
    url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("WEBPILOT_OPEN_URL", raising=False)
    with pytest.raises(ValueError, match="WEBPILOT_OPEN_URL"):
        model_with(url=url)


def test_it_is_chosen_by_its_address_and_needs_a_price(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("GEMINI_API_KEY", "ANTHROPIC_API_KEY", "WEBPILOT_PROVIDER", "WEBPILOT_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("WEBPILOT_OPEN_URL", "https://gpu.example/v1")
    assert provider() == "open"
    for wrong in ("", "cheap", "-1", "nan", "inf"):
        monkeypatch.setenv("WEBPILOT_GPU_USD_PER_HOUR", wrong)
        with pytest.raises(ValueError, match="GPU_USD_PER_HOUR"):
            choose_model()
    monkeypatch.setenv("WEBPILOT_GPU_USD_PER_HOUR", "0.5")
    model = choose_model()
    assert isinstance(model, OpenVLM)
    assert model.name == open_vlm.DEFAULT_MODEL
