"""The Gemini adapter against a fake HTTP server: no key, no cost."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from google import genai
from google.genai import types

from webpilot.models.base import ModelError
from webpilot.models.choose import choose_model, provider
from webpilot.models.gemini import GeminiModel
from webpilot.perception.page_state import PageState

PAGE = PageState(url="http://localhost/", title="Formular", elements=(), text="Seitentext")
GOOD = json.dumps(
    {
        "plan": ["a"],
        "action": {"kind": "click", "element_id": None, "x": 5, "y": 6, "reason": "r"},
    }
)


def reply(text: str, status: str = "completed") -> dict[str, Any]:
    return {
        "id": "i1", "object": "interaction", "model": "gemini-helium", "status": status,
        "created": "2026-12-22T00:00:00Z", "updated": "2026-12-22T00:00:00Z",
        "steps": [{"type": "model_output", "content": [{"type": "text", "text": text}]}],
        "usage": {
            "total_input_tokens": 1000, "total_output_tokens": 100, "total_thought_tokens": 50,
        },
    }  # fmt: skip


def model_with(*replies: dict[str, Any] | int) -> tuple[GeminiModel, list[dict[str, Any]]]:
    sent: list[dict[str, Any]] = []
    queue = list(replies)

    def handle(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        answer = queue.pop(0)
        if isinstance(answer, int):
            return httpx.Response(answer, json={"error": {"code": answer, "message": "nope"}})
        return httpx.Response(200, json=answer)

    options = types.HttpOptions(
        httpx_client=httpx.Client(transport=httpx.MockTransport(handle)),
        retry_options=types.HttpRetryOptions(attempts=1),
    )
    return GeminiModel(client=genai.Client(api_key="test", http_options=options)), sent


def propose(model: GeminiModel) -> Any:
    return model.propose_action("Ziel", PAGE, b"png", [], timeout_s=30)


def test_the_answer_becomes_a_typed_action_and_thinking_is_paid_for() -> None:
    model, sent = model_with(reply(GOOD))
    proposal, usage = propose(model)
    assert (proposal.action.x, proposal.action.y) == (5, 6)
    assert usage.cost_usd == pytest.approx(1000 * 1.5e-6 + 150 * 7.5e-6)
    assert sent[0]["store"] is False
    assert "const" not in json.dumps(sent[0]["response_format"]["schema"])
    assert "Seitentext" not in sent[0]["system_instruction"]


def test_an_incomplete_answer_is_asked_again() -> None:
    model, sent = model_with(reply("{", "incomplete"), reply(GOOD))
    _, usage = propose(model)
    assert len(sent) == 2
    assert usage.input_tokens == 2000


@pytest.mark.parametrize(("status", "message"), [(429, "rate limit"), (400, "API error 400")])
def test_failures_become_model_errors(status: int, message: str) -> None:
    model, _ = model_with(status)
    with pytest.raises(ModelError, match=message):
        propose(model)


def test_the_key_decides_the_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("GEMINI_API_KEY", "ANTHROPIC_API_KEY", "WEBPILOT_OPEN_URL", "WEBPILOT_PROVIDER"):
        monkeypatch.delenv(name, raising=False)
    assert provider() is None
    with pytest.raises(ValueError, match="no API key"):
        choose_model()
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    assert isinstance(choose_model(), GeminiModel)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "a")
    with pytest.raises(ValueError, match="more than one model"):
        provider()
    monkeypatch.setenv("WEBPILOT_PROVIDER", "claude")
    assert provider() == "claude"
