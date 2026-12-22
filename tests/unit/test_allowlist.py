from __future__ import annotations

from pathlib import Path

import pytest

from webpilot.policy.allowlist import Allowlist, NotAllowedError


@pytest.mark.parametrize(
    "url", ["https://www.muenchen.de/", "http://localhost.evil.com/", "ftp://localhost/", "x"]
)
def test_only_local_pages_can_be_started(url: str) -> None:
    with pytest.raises(NotAllowedError):
        Allowlist.for_start_url(url)


@pytest.mark.parametrize(
    ("url", "allowed"),
    [
        ("http://localhost:5000/next?x=1", True),
        ("about:blank", True),
        ("http://localhost:9999/", False),
        ("https://localhost:5000/", False),
        ("http://localhost:5000@evil.com/", False),
        ("file:///C:/Users/", False),
    ],
)
def test_a_run_stays_on_its_origin(url: str, allowed: bool) -> None:
    assert Allowlist.for_start_url("http://localhost:5000/form").allows(url) is allowed


def test_file_pages_stay_in_their_folder(tmp_path: Path) -> None:
    site = tmp_path / "site"
    rules = Allowlist.for_start_url((site / "a.html").as_uri())
    assert rules.allows((site / "b.html").as_uri())
    assert not rules.allows((tmp_path / "secret.txt").as_uri())
    assert not rules.allows(site.as_uri() + "/../secret.txt")
    assert not rules.allows(site.as_uri() + "/%2e%2e/secret.txt")
