"""Picks the adapter that fits the key the user has."""

from __future__ import annotations

import os

from webpilot.models.base import VisionLLM
from webpilot.models.frontier import FrontierModel
from webpilot.models.gemini import GeminiModel
from webpilot.models.open_vlm import URL_VARIABLE, OpenVLM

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
    match provider():
        case "gemini":
            return GeminiModel()
        case "claude":
            return FrontierModel()
        case "open":
            return OpenVLM()
    raise ValueError("no API key found; copy .env.example to .env and fill in one key")
