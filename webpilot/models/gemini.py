"""Adapter for Google Gemini, through Google's official SDK and its Interactions API."""

from __future__ import annotations

import base64
import os
from typing import Any

from google import genai
from google.genai import types
from google.genai._interactions import (  # the SDK exports these errors nowhere else
    APIConnectionError,
    APIStatusError,
    RateLimitError,
)

from webpilot.models.base import ModelError
from webpilot.models.structured import Answer, Effort, StructuredModel

DEFAULT_MODEL = "gemini-helium"  # the strongest Gemini that also has a free tier


class GeminiModel(StructuredModel):
    # Paid-tier list prices as of 2026-12-22. Output includes thinking. On the free tier
    # nothing is charged, so the reported cost is what the run would have cost.
    prices = {  # noqa: RUF012
        "gemini-helium": (1.50, 7.50),
        "gemini-4-hydrogen": (1.50, 7.50),
        "gemini-4-neon": (3.00, 15.00),
        "gemini-4-carbon": (4.00, 20.00),
    }

    def __init__(
        self,
        model: str | None = None,
        check_model: str | None = None,
        client: genai.Client | None = None,
    ) -> None:
        super().__init__(
            model or os.environ.get("WEBPILOT_MODEL") or DEFAULT_MODEL,
            check_model or os.environ.get("WEBPILOT_CHECK_MODEL") or DEFAULT_MODEL,
        )
        if client is None:
            key = os.environ.get("GEMINI_API_KEY")
            if not key:
                raise ValueError("no Gemini API key found; fill in GEMINI_API_KEY in .env")
            # Free keys allow few requests per minute, so wait out rate limits patiently.
            retry = types.HttpRetryOptions(attempts=5, initial_delay=4, max_delay=30)
            client = genai.Client(api_key=key, http_options=types.HttpOptions(retry_options=retry))
        self._client = client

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
        content: list[Any] = [{"type": "text", "text": text}]
        if image:
            data = base64.standard_b64encode(image).decode()
            content.insert(0, {"type": "image", "data": data, "mime_type": "image/png"})
        try:
            response: Any = self._client.interactions.create(
                model=model,
                system_instruction=system,
                input=content,
                response_format={
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": _without_const(schema),
                },
                generation_config={"thinking_level": effort, "max_output_tokens": 8_000},
                store=False,  # otherwise Google keeps each request for days
                timeout=timeout_s,
            )
        except RateLimitError as error:
            raise ModelError(
                "Gemini's rate limit or daily quota is used up; try again later"
            ) from error
        except APIStatusError as error:
            raise ModelError(f"API error {error.status_code}: {error.message}") from error
        except APIConnectionError as error:
            raise ModelError(f"could not reach the API: {error}") from error

        used = response.usage
        usage = self._cost(
            model,
            model,
            (used.total_input_tokens or 0) if used else 0,
            ((used.total_output_tokens or 0) + (used.total_thought_tokens or 0)) if used else 0,
        )
        if response.status != "completed":
            problem = f"the answer stopped early ({response.status})"
            return Answer(text="", usage=usage, problem=problem)
        return Answer(text=response.output_text or "", usage=usage)


def _without_const(node: Any) -> Any:
    """Gemini documents `enum` but not `const`; a one-value enum means the same."""
    if isinstance(node, dict):
        changed = {key: _without_const(value) for key, value in node.items() if key != "const"}
        if "const" in node:
            changed |= {"type": "string", "enum": [node["const"]]}
        return changed
    return [_without_const(item) for item in node] if isinstance(node, list) else node
