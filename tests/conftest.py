from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from webpilot.actions.executor import BrowserSession
from webpilot.policy.allowlist import Allowlist

FIXTURES = Path(__file__).parent / "fixtures"
Open = Callable[[str], BrowserSession]


@pytest.fixture
def open_page() -> Iterator[Open]:
    """Open a page from tests/fixtures in a fresh browser."""
    sessions = []

    def open_(name: str) -> BrowserSession:
        session = BrowserSession(Allowlist(folder=FIXTURES), timeout_ms=2_000, key_delay_ms=0)
        session.__enter__()
        sessions.append(session)
        session.goto((FIXTURES / name).as_uri())
        return session

    yield open_
    for session in sessions:
        session.close()
