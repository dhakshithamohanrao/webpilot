"""Adapter for an open vision model on your own or a rented GPU, served by vLLM.

vLLM offers the same interface as OpenAI. The answer is forced into the JSON schema while it is
written, so it always has the right shape unless it is cut off.
"""

from __future__ import annotations

import base64
import os
import time
from ipaddress import ip_address
from math import exp
from typing import Any
from urllib.parse import urlsplit

import httpx

from webpilot.models.base import ModelError, Usage
from webpilot.models.structured import Answer, Effort, StructuredModel

DEFAULT_MODEL = "Qwen/Qwen3-VL-8B-Instruct"
URL_VARIABLE = "WEBPILOT_OPEN_URL"
_MAX_ANSWER = 1_500  # an answer is a short plan and one action


class OpenVLM(StructuredModel):
    """Costs GPU time instead of tokens: each call is charged for as long as it takes."""

    def __init__(
        self,
        model: str | None = None,
        check_model: str | None = None,
        url: str | None = None,
        usd_per_hour: float | None = None,
        transport: httpx.BaseTransport | None = None,
        rate_answers: bool = False,
        temperature: float = 0,
    ) -> None:
        """`rate_answers`: also report how sure the model was, for the router.
        `temperature`: chance in the answers, for training."""
        self._temperature = temperature
        self._rate = rate_answers
        self.name = model or os.environ.get("WEBPILOT_MODEL") or DEFAULT_MODEL
        self.check_name = check_model or os.environ.get("WEBPILOT_CHECK_MODEL") or self.name
        address = (url or os.environ.get(URL_VARIABLE) or "").rstrip("/")
        _refuse_open_lines(address)
        if usd_per_hour is None:
            usd_per_hour = _price()
        self.usd_per_hour = usd_per_hour
        key = os.environ.get("WEBPILOT_OPEN_KEY")
        self._http = httpx.Client(
            base_url=address,
            headers={"Authorization": f"Bearer {key}"} if key else {},
            transport=transport,
        )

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
        request = {
            "model": model,
            "messages": messages(system, text, image),
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "answer", "schema": schema, "strict": True},
            },
            "max_tokens": _MAX_ANSWER,
            "temperature": self._temperature,
        }
        if self._rate:
            request["logprobs"] = True
        started = time.monotonic()

        def used(tokens_in: int = 0, tokens_out: int = 0) -> Usage:
            hours = (time.monotonic() - started) / 3600
            return Usage(
                input_tokens=tokens_in,
                output_tokens=tokens_out,
                cost_usd=hours * self.usd_per_hour,
            )

        try:
            response = self._http.post("/chat/completions", json=request, timeout=timeout_s)
        except httpx.TimeoutException as error:
            raise ModelError("the model server took too long", used()) from error
        except httpx.HTTPError as error:
            raise ModelError(f"could not reach the model server: {error}", used()) from error
        if response.status_code != 200:
            why = f"the model server answered {response.status_code}: {response.text[:200]}"
            raise ModelError(why, used())
        try:
            data = response.json()
            choice, tokens = data["choices"][0], data.get("usage") or {}
            content, reason = choice["message"]["content"], choice["finish_reason"]
        except (ValueError, KeyError, IndexError, TypeError) as error:
            raise ModelError("the model server sent something unreadable", used()) from error
        usage = used(tokens.get("prompt_tokens", 0), tokens.get("completion_tokens", 0))
        if reason != "stop":
            return Answer(text="", usage=usage, problem=f"the answer stopped early ({reason})")
        return Answer(text=content or "", usage=usage, confidence=_confidence(choice))


def _confidence(choice: dict[str, Any]) -> float | None:
    """The chance of the least certain token of the action, after the free text of its reason."""
    try:
        tokens = [(t["token"], float(t["logprob"])) for t in choice["logprobs"]["content"]]
    except (KeyError, TypeError, ValueError):
        return None
    start = "".join(token for token, _ in tokens).rfind('"kind"')
    if start < 0:
        return None
    place, lowest = 0, 0.0
    for token, chance in tokens:
        place += len(token)
        if place > start:
            lowest = min(lowest, chance)
    return exp(lowest)


def messages(system: str, text: str, image: bytes) -> list[dict[str, Any]]:
    content: list[dict[str, Any]] = [{"type": "text", "text": text}]
    if image:
        data = base64.standard_b64encode(image).decode()
        url = {"url": f"data:image/png;base64,{data}"}
        content.insert(0, {"type": "image_url", "image_url": url})
    return [{"role": "system", "content": system}, {"role": "user", "content": content}]


def _refuse_open_lines(address: str) -> None:
    """Screenshots hold personal data, so they only leave this computer encrypted."""
    if not address:
        raise ValueError(f"set {URL_VARIABLE}, for example to http://localhost:8000/v1")
    parts = urlsplit(address)
    host = parts.hostname or ""
    try:
        local = ip_address(host).is_loopback
    except ValueError:
        local = host == "localhost"
    if parts.scheme != "https" and not (parts.scheme == "http" and local):
        raise ValueError(f"{URL_VARIABLE} must start with https://, or be on this computer")


def _price() -> float:
    text = os.environ.get("WEBPILOT_GPU_USD_PER_HOUR")
    try:
        price = float(text or "")
    except ValueError:
        price = -1
    if not 0 <= price < float("inf"):
        raise ValueError(
            "set WEBPILOT_GPU_USD_PER_HOUR to what the GPU costs (0 for your own), "
            "or the cost limit cannot work"
        )
    return price
