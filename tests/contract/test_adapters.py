"""Every adapter has to turn the same ten recorded pages into valid actions.

The model servers are fakes: this checks the way there and back, not how clever a model is. To ask
the real model that .env points to (ten questions, may cost a few cents), set WEBPILOT_LIVE=1.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import anthropic
import httpx
import httpx2
import jsonschema
import pytest
from dotenv import load_dotenv
from google import genai
from google.genai import types

from webpilot.models.base import Proposal, VisionLLM
from webpilot.models.choose import choose_model
from webpilot.models.frontier import FrontierModel
from webpilot.models.gemini import GeminiModel
from webpilot.models.open_vlm import OpenVLM
from webpilot.perception.page_state import PageState
from webpilot.team.documents import Page
from webpilot.team.setup import crew_of

RECORDED = json.loads(
    (Path(__file__).parents[1] / "fixtures" / "page_states.json").read_text(encoding="utf-8")
)
Sent = list[dict[str, Any]]


def claude(answer: str, sent: Sent) -> VisionLLM:
    def handle(request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content)
        sent.append(body["output_config"]["format"]["schema"] | {"said": str(body["messages"])})
        return httpx2.Response(
            200,
            json={
                "id": "m", "type": "message", "role": "assistant", "model": body["model"],
                "content": [{"type": "text", "text": answer}], "stop_reason": "end_turn",
                "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1},
            },
        )  # fmt: skip

    http = anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handle))
    return FrontierModel(
        "claude-opus-5-6", client=anthropic.Anthropic(api_key="t", http_client=http)
    )


def gemini(answer: str, sent: Sent) -> VisionLLM:
    def handle(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        sent.append(body["response_format"]["schema"] | {"said": str(body["input"])})
        return httpx.Response(
            200,
            json={
                "id": "i", "object": "interaction", "model": "m", "status": "completed",
                "created": "2026-12-22T00:00:00Z", "updated": "2026-12-22T00:00:00Z",
                "steps": [
                    {"type": "model_output", "content": [{"type": "text", "text": answer}]}
                ],
            },
        )  # fmt: skip

    options = types.HttpOptions(httpx_client=httpx.Client(transport=httpx.MockTransport(handle)))
    return GeminiModel("gemini-helium", client=genai.Client(api_key="t", http_options=options))


def open_model(answer: str, sent: Sent) -> VisionLLM:
    def handle(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        schema = body["response_format"]["json_schema"]["schema"]
        sent.append(schema | {"said": str(body["messages"])})
        choice = {"message": {"content": answer}, "finish_reason": "stop"}
        return httpx.Response(200, json={"choices": [choice]})

    return OpenVLM(
        "m", url="http://localhost/v1", usd_per_hour=1, transport=httpx.MockTransport(handle)
    )


@pytest.mark.parametrize("adapter", [claude, gemini, open_model])
@pytest.mark.parametrize("case", RECORDED, ids=lambda case: str(case["task"]))
def test_the_same_page_gives_the_same_action(
    adapter: Callable[[str, Sent], VisionLLM], case: dict[str, Any]
) -> None:
    page, right = PageState.model_validate(case["page"]), case["proposal"]
    sent: Sent = []
    proposal, _ = adapter(json.dumps(right), sent).propose_action(
        "Ziel", page, b"png", [], timeout_s=5
    )
    assert proposal == Proposal.model_validate(right)
    (request,) = sent
    assert page.title in request.pop("said")
    # A server that enforces the schema has to be able to write this answer, and no nonsense.
    jsonschema.validate(right, request)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(right | {"action": {"kind": "explode", "reason": "r"}}, request)


@pytest.mark.skipif(not os.environ.get("WEBPILOT_LIVE"), reason="asks a real model")
@pytest.mark.parametrize("case", RECORDED, ids=lambda case: str(case["task"]))
def test_the_real_model_answers_with_a_valid_action(case: dict[str, Any]) -> None:
    load_dotenv(Path(".env"))
    page = PageState.model_validate(case["page"])
    blank = (Path(__file__).parent / "blank.png").read_bytes()
    proposal, _ = choose_model().propose_action("Fill in the form.", page, blank, [], timeout_s=120)
    target = getattr(proposal.action, "element_id", None)
    assert target is None or page.element(target)


@pytest.mark.parametrize("adapter", [claude, gemini, open_model])
def test_every_model_can_plan_review_and_read(adapter: Callable[[str, Sent], VisionLLM]) -> None:
    plan = {"done": ["Name"], "sub_goal": "Press Weiter.", "remaining": []}
    review = {"problems": ["The IBAN is missing."], "ok": False}
    fact = {"name": "Baujahr", "value": "2019", "quote": "Baujahr: 2019", "confidence": 0.9}
    page = Page(text="Baujahr: 2019", picture=b"png")
    asks: list[tuple[dict[str, Any], Callable[[Any], tuple[Any, Any]]]] = [
        (plan, lambda model: model.make_plan("Frage", timeout_s=5)),
        (review, lambda model: model.review("Frage", timeout_s=5)),
        ({"facts": [fact]}, lambda model: model.read_page(page, timeout_s=5)),
    ]
    for answer, ask in asks:
        sent: Sent = []
        model = adapter(json.dumps(answer), sent)
        crew: list[Any] = list(crew_of(model))
        assert crew == [model] * 3
        found, _ = ask(model)
        assert found.model_dump() == answer
        (request,) = sent
        said = request.pop("said")
        assert ("Frage" in said) or ("Baujahr: 2019" in said)
        assert ("image" in said) is ("facts" in answer)  # no empty picture with a question
        jsonschema.validate(answer, request)
