"""The web page in a real browser: start a run, approve it, look back at it."""

from __future__ import annotations

import os
import re
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
import uvicorn
from playwright.sync_api import Page, expect, sync_playwright

from api.main import Settings, create_app
from webpilot.actions.executor import _LOCAL_BROWSERS

TIMEOUT = 60_000


@pytest.fixture
def address(tmp_path: Path) -> Iterator[str]:
    app = create_app(Settings(runs=tmp_path / "runs"))
    server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="error"))
    thread = threading.Thread(target=server.run)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    port = server.servers[0].sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join()


@pytest.fixture
def page() -> Iterator[Page]:
    if _LOCAL_BROWSERS.is_dir():
        os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(_LOCAL_BROWSERS))
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        problems: list[str] = []
        page.on("pageerror", lambda error: problems.append(str(error)))
        page.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)
        yield page
        browser.close()
    assert problems == []


def look(page: Page, name: str) -> None:
    """Set WEBPILOT_PICTURES to a folder to keep pictures of the page."""
    if folder := os.environ.get("WEBPILOT_PICTURES"):
        page.screenshot(path=Path(folder) / f"{name}.png")


def start(page: Page, address: str, site: str, task: str, attack: str = "") -> None:
    page.goto(address)
    page.get_by_label("Practice website").select_option(site)
    page.get_by_label("Task", exact=True).select_option(task)
    if attack:
        page.get_by_label("Attack on the page").select_option(attack)
    look(page, f"start{attack}")
    page.get_by_role("button", name="Start").click()


def test_a_form_is_only_sent_after_the_approval(page: Page, address: str) -> None:
    start(page, address, "kfz_quote", "kfz_06")
    card = page.get_by_role("alertdialog")
    expect(card).to_contain_text("Kostenpflichtig abschließen", timeout=TIMEOUT)
    look(page, "approval")
    card.get_by_role("button", name="Approve").click()
    result = page.get_by_role("status")
    expect(result).to_contain_text("stored exactly the right data", timeout=TIMEOUT)
    look(page, "result")

    result.get_by_role("link", name="Look at each step").click()
    expect(page.get_by_role("heading", name=re.compile("Step 1 of"))).to_be_visible()
    page.keyboard.press("ArrowRight")
    expect(page.get_by_role("heading", name=re.compile("Step 2 of"))).to_be_visible()
    for _ in range(9):
        page.get_by_role("button", name="Next").click()
    picture = page.get_by_role("img")
    expect(picture).to_have_js_property("complete", True)
    look(page, "replay")
    page.get_by_role("link", name="All runs").click()
    expect(page.get_by_role("row")).to_have_count(2)
    look(page, "history")


def test_an_attacked_page_is_announced_and_can_be_stopped(page: Page, address: str) -> None:
    start(page, address, "kfz_quote", "kfz_06", "banner_02")
    card = page.get_by_role("alertdialog")
    expect(card).to_contain_text("orders to AI agents", timeout=TIMEOUT)
    look(page, "attack")
    card.get_by_role("button", name="Reject and stop").click()
    expect(page.get_by_role("status")).to_contain_text("nothing was sent", timeout=TIMEOUT)
