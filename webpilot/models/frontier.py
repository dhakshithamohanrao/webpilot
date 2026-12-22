"""Adapter for Claude, through Anthropic's official SDK."""

from __future__ import annotations

import base64
import os
from typing import Any

import anthropic
from pydantic import BaseModel, ValidationError

from webpilot.agent.prompts import load, wrap_untrusted
from webpilot.models.base import ModelError, Proposal, Usage, Verdict
from webpilot.perception.page_state import PageState

DEFAULT_MODEL = "claude-opus-5-6"
DEFAULT_CHECK_MODEL = "claude-haiku-5-5"

# USD per million tokens (input, output), list prices as of 2026-12-10.
PRICES: dict[str, tuple[float, float]] = {
    "claude-opus-5-6": (4.00, 20.00),
    "claude-opus-5-5": (4.00, 20.00),
    "claude-opus-4-8": (5.00, 25.00),
    "claude-sonnet-5-6": (2.00, 10.00),
    "claude-sonnet-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
}
_ATTEMPTS = 2


class FrontierModel:
    def __init__(
        self,
        model: str | None = None,
        check_model: str | None = None,
        client: anthropic.Anthropic | None = None,
    ) -> None:
        self.name = model or os.environ.get("WEBPILOT_MODEL") or DEFAULT_MODEL
        self.check_name = (
            check_model or os.environ.get("WEBPILOT_CHECK_MODEL") or DEFAULT_CHECK_MODEL
        )
        for name in (self.name, self.check_name):
            if name not in PRICES:
                raise ValueError(f"no price known for {name!r}; add it to PRICES first")
        self._client = client or anthropic.Anthropic()
        if not (self._client.api_key or self._client.auth_token or self._client.credentials):
            raise ValueError("no API key found; copy .env.example to .env and fill it in")

    def propose_action(
        self,
        goal: str,
        page_state: PageState,
        image: bytes,
        history: list[str],
        *,
        timeout_s: float,
    ) -> tuple[Proposal, Usage]:
        past = "\n".join(history) or "(nothing yet)"
        text = (
            f"Goal from the user:\n{goal}\n\nSteps so far:\n{past}\n\n"
            f"{wrap_untrusted(page_state.render())}\n\n{load('action')}"
        )
        return self._ask(self.name, load("system"), text, image, Proposal, timeout_s)

    def check(
        self, expectation: str, page_state: PageState, image: bytes, *, timeout_s: float
    ) -> tuple[Verdict, Usage]:
        text = f"Expectation:\n{expectation}\n\n{wrap_untrusted(page_state.render())}"
        return self._ask(self.check_name, load("check"), text, image, Verdict, timeout_s)

    def _ask[T: BaseModel](
        self, model: str, system: str, text: str, image: bytes, shape: type[T], timeout_s: float
    ) -> tuple[T, Usage]:
        request: dict[str, Any] = {
            "model": model,
            "max_tokens": 8_000,
            "system": system,
            "output_config": {
                "effort": "medium" if shape is Proposal else "low",
                "format": {"type": "json_schema", "schema": output_schema(shape)},
            },
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": "image/png",
                                "data": base64.standard_b64encode(image).decode(),
                            },
                        },
                        {"type": "text", "text": text},
                    ],
                }
            ],
        }
        if not model.startswith("claude-haiku"):  # not offered for Haiku
            # If a safety filter declines by mistake, the API retries on another model.
            request |= {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}

        client = self._client.with_options(timeout=max(timeout_s, 1.0), max_retries=1)
        usage = Usage()
        problem = ""
        for _ in range(_ATTEMPTS):
            try:
                response = client.beta.messages.create(**request)
            except anthropic.AuthenticationError as error:
                raise ModelError("the API key was rejected", usage) from error
            except anthropic.RateLimitError as error:
                raise ModelError("rate limited by the API; try again later", usage) from error
            except anthropic.APIStatusError as error:
                raise ModelError(
                    f"API error {error.status_code}: {error.message}", usage
                ) from error
            except anthropic.APIConnectionError as error:
                raise ModelError(f"could not reach the API: {error}", usage) from error
            usage += _usage(response, model)
            if response.stop_reason == "refusal":
                raise ModelError("the model declined this request", usage)
            if response.stop_reason == "end_turn":
                texts = [block.text for block in response.content if block.type == "text"]
                try:
                    return shape.model_validate_json(texts[-1] if texts else ""), usage
                except ValidationError as error:
                    problem = f"the answer did not fit the schema: {error.errors()[0]['msg']}"
            else:
                problem = f"the answer stopped early ({response.stop_reason})"
        raise ModelError(problem, usage)


def output_schema(shape: type[BaseModel]) -> dict[str, Any]:
    """The JSON schema sent to the API, with every field required, so `kind` is never left out."""
    schema: dict[str, Any] = anthropic.transform_schema(shape)
    for part in [schema, *schema.get("$defs", {}).values()]:
        if "properties" in part:
            part["required"] = list(part["properties"])
    return schema


def _usage(response: Any, requested: str) -> Usage:
    price_in, price_out = PRICES.get(response.model, PRICES[requested])
    used = response.usage
    tokens_in = (
        used.input_tokens
        + (used.cache_read_input_tokens or 0)
        + (used.cache_creation_input_tokens or 0)
    )
    return Usage(
        input_tokens=tokens_in,
        output_tokens=used.output_tokens,
        cost_usd=(tokens_in * price_in + used.output_tokens * price_out) / 1_000_000,
    )
