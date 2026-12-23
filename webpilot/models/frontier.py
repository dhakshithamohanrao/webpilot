"""Adapter for Claude, through Anthropic's official SDK."""

from __future__ import annotations

import base64
import os
from typing import Any

import anthropic

from webpilot.models.base import ModelError
from webpilot.models.structured import Answer, Effort, StructuredModel

DEFAULT_MODEL = "claude-opus-5-6"
DEFAULT_CHECK_MODEL = "claude-haiku-5-5"


class FrontierModel(StructuredModel):
    # List prices as of 2026-12-10.
    prices = {  # noqa: RUF012
        "claude-opus-5-6": (4.00, 20.00),
        "claude-opus-5-5": (4.00, 20.00),
        "claude-opus-4-8": (5.00, 25.00),
        "claude-sonnet-5-6": (2.00, 10.00),
        "claude-sonnet-5": (2.00, 10.00),
        "claude-haiku-5-5": (0.10, 0.50),
    }

    def __init__(
        self,
        model: str | None = None,
        check_model: str | None = None,
        client: anthropic.Anthropic | None = None,
    ) -> None:
        super().__init__(
            model or os.environ.get("WEBPILOT_MODEL") or DEFAULT_MODEL,
            check_model or os.environ.get("WEBPILOT_CHECK_MODEL") or DEFAULT_CHECK_MODEL,
        )
        self._client = client or anthropic.Anthropic()
        if not (self._client.api_key or self._client.auth_token or self._client.credentials):
            raise ValueError("no API key found; copy .env.example to .env and fill it in")

    def _call(
        self,
        model: str,
        system: str,
        text: str,
        image: bytes,
        schema: dict[str, Any],
        effort: Effort,
        timeout_s: float,
    ) -> Answer:
        source = {
            "type": "base64",
            "media_type": "image/png",
            "data": base64.standard_b64encode(image).decode(),
        }
        content: list[dict[str, Any]] = [{"type": "text", "text": text}]
        if image:
            content.insert(0, {"type": "image", "source": source})
        request: dict[str, Any] = {
            "model": model,
            "max_tokens": 8_000,
            "system": system,
            "output_config": {
                "effort": effort,
                "format": {"type": "json_schema", "schema": schema},
            },
            "messages": [{"role": "user", "content": content}],
        }
        if not model.startswith("claude-haiku"):  # not offered for Haiku
            # If a safety filter declines by mistake, the API retries on another model.
            request |= {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
        client = self._client.with_options(timeout=timeout_s, max_retries=1)
        try:
            response = client.beta.messages.create(**request)
        except anthropic.AuthenticationError as error:
            raise ModelError("the API key was rejected") from error
        except anthropic.RateLimitError as error:
            raise ModelError("rate limited by the API; try again later") from error
        except anthropic.APIStatusError as error:
            raise ModelError(f"API error {error.status_code}: {error.message}") from error
        except anthropic.APIConnectionError as error:
            raise ModelError(f"could not reach the API: {error}") from error

        used = response.usage
        tokens_in = (
            used.input_tokens
            + (used.cache_read_input_tokens or 0)
            + (used.cache_creation_input_tokens or 0)
        )
        usage = self._cost(response.model, model, tokens_in, used.output_tokens)
        if response.stop_reason == "refusal":
            raise ModelError("the model declined this request", usage)
        if response.stop_reason != "end_turn":
            problem = f"the answer stopped early ({response.stop_reason})"
            return Answer(text="", usage=usage, problem=problem)
        texts = [block.text for block in response.content if block.type == "text"]
        return Answer(text=texts[-1] if texts else "", usage=usage)
