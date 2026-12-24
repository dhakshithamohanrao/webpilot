"""Picks the adapter that fits the key the user has."""

from __future__ import annotations

import os
from pathlib import Path

from webpilot.models.base import VisionLLM
from webpilot.models.frontier import FrontierModel
from webpilot.models.gemini import GeminiModel
from webpilot.models.open_vlm import DEFAULT_MODEL as OPEN_DEFAULT
from webpilot.models.open_vlm import URL_VARIABLE, OpenVLM
from webpilot.models.router import Learned, Router, by_rules

_LARGE = "gemini or claude"
KEYS = {"gemini": "GEMINI_API_KEY", "claude": "ANTHROPIC_API_KEY", "open": URL_VARIABLE}


def provider() -> str | None:
    """`WEBPILOT_PROVIDER` if set, else the provider whose key is filled in."""
    chosen = os.environ.get("WEBPILOT_PROVIDER")
    if chosen:
        if chosen not in KEYS:
            raise ValueError(f"WEBPILOT_PROVIDER must be one of: {', '.join(KEYS)}")
        return chosen
    filled = [name for name, key in KEYS.items() if os.environ.get(key)]
    if len(filled) > 1:
        raise ValueError("more than one model is set up; choose one with WEBPILOT_PROVIDER in .env")
    return filled[0] if filled else None


def choose_model() -> VisionLLM:
    """One model, or two if `WEBPILOT_ROUTER` is set. With two, call this for every run."""
    how = os.environ.get("WEBPILOT_ROUTER")
    if not how:
        return _one_model()
    large = _one_model()
    if isinstance(large, OpenVLM):
        raise ValueError(f"WEBPILOT_ROUTER needs a large model; set WEBPILOT_PROVIDER to {_LARGE}")
    name = os.environ.get("WEBPILOT_SMALL_MODEL")
    small: VisionLLM
    if os.environ.get(URL_VARIABLE):
        small = OpenVLM(name or OPEN_DEFAULT, rate_answers=True)
    elif name:
        small = type(large)(name)
    else:
        raise ValueError(f"WEBPILOT_ROUTER needs a small model; set {URL_VARIABLE} or its name")
    return Router(small, large, by_rules if how == "rules" else Learned.load(Path(how)))


def _one_model() -> FrontierModel | GeminiModel | OpenVLM:
    match provider():
        case "gemini":
            return GeminiModel()
        case "claude":
            return FrontierModel()
        case "open":
            return OpenVLM()
    raise ValueError("no API key found; copy .env.example to .env and fill in one key")
