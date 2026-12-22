"""Prompt texts, kept as files so that every change shows up in version control."""

from __future__ import annotations

import hashlib
import secrets
from importlib.resources import files


def load(name: str) -> str:
    return files(__name__).joinpath(f"{name}.md").read_text(encoding="utf-8").strip()


def prompt_hash() -> str:
    """Identifies the prompt version a run used."""
    joined = "\n".join(load(name) for name in ("system", "action", "check"))
    return hashlib.sha256(joined.encode()).hexdigest()[:12]


def wrap_untrusted(text: str) -> str:
    """Fence website text. The random code stops a page from closing the fence itself."""
    code = secrets.token_hex(6)
    return f"<<<untrusted page {code}\n{text}\nuntrusted page {code}>>>"
