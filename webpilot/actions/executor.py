"""Carries out actions in a real browser."""

from __future__ import annotations

import os
import secrets
from collections.abc import Iterable
from pathlib import Path
from types import TracebackType
from typing import Self

from playwright.sync_api import (
    Browser,
    BrowserContext,
    Error,
    Locator,
    Page,
    Playwright,
    Route,
    sync_playwright,
)
from pydantic import BaseModel

from webpilot.actions.schema import (
    Action,
    AskHuman,
    Click,
    Finish,
    Navigate,
    Scroll,
    Select,
    Type,
    Upload,
    UseSkill,
    Wait,
)
from webpilot.perception.ax_tree import scan
from webpilot.perception.elements import Box
from webpilot.perception.page_state import PageState
from webpilot.policy.allowlist import Allowlist
from webpilot.policy.engine import ENGINE, Ruling

# Browsers format these themselves, so typing key by key does not work.
_PICKER_TYPES = {"date", "time", "month", "week", "datetime-local", "color", "range"}
# Used instead of Playwright's default folder on drive C: if it exists (see README).
_LOCAL_BROWSERS = Path(__file__).parents[2] / ".cache" / "browsers"
_READING = {"GET", "HEAD", "OPTIONS"}
_TEXT_BOXES_JS = """() => {
  const out = [];
  const add = (text, r) => {
    if (text.trim() && r.width && r.height && r.bottom > 0 && r.top < innerHeight)
      out.push([text, r.x, r.y, r.width, r.height]);
  };
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let node; (node = walker.nextNode());) {
    const range = document.createRange();
    range.selectNodeContents(node);
    for (const r of range.getClientRects()) add(node.data, r);
  }
  document.querySelectorAll("input, textarea").forEach((e) => {
    if (!/^(checkbox|radio|hidden)$/.test(e.type)) add(e.value, e.getBoundingClientRect());
  });
  return out;
}"""
_GONE = ("not attached", "detached", "context was destroyed", "stale")


class ActionResult(BaseModel):
    ok: bool
    error: str | None = None
    value_after: str | None = None
    """What the field holds after typing or selecting; None when it cannot be read."""


class BrowserSession:
    """One browser tab that only opens addresses on its allowlist."""

    def __init__(
        self,
        allowlist: Allowlist,
        *,
        headless: bool = True,
        timeout_ms: int = 5_000,
        key_delay_ms: int = 15,
        page: Page | None = None,
        files: Iterable[Path] = (),
    ) -> None:
        self._allowlist = allowlist
        self._headless = headless
        self._timeout = timeout_ms
        self._key_delay = key_delay_ms
        self._attr = f"data-wp-{secrets.token_hex(4)}"
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._borrowed = page is not None
        self._page = page
        self.guard_sending = False
        """While True, pages can only send data during an action that `may_send`."""
        self._may_send = False
        self.files = {path.name: path for path in files}
        """The only files on this computer that can be uploaded."""
        self.blocked: list[str] = []

    # --- lifecycle -----------------------------------------------------------------

    def __enter__(self) -> Self:
        if self._page is None:
            if _LOCAL_BROWSERS.is_dir():
                os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(_LOCAL_BROWSERS))
            self._playwright = sync_playwright().start()
            try:
                self._launch(self._playwright)
            except BaseException:
                self.close()
                raise
        self._watch(self.page.context)
        return self

    def _launch(self, playwright: Playwright) -> None:
        remote = os.environ.get("WEBPILOT_BROWSER_WS")
        chromium = playwright.chromium
        self._browser = (
            chromium.connect(remote) if remote else chromium.launch(headless=self._headless)
        )
        context = self._browser.new_context(
            viewport={"width": 1280, "height": 800}, locale="de-DE", service_workers="block"
        )
        self._page = context.new_page()

    def _watch(self, context: BrowserContext) -> None:
        context.set_default_timeout(self._timeout)
        context.route("**/*", self._filter)
        context.on("page", self._on_new_page)

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        if not self._borrowed:
            if self._browser:
                self._browser.close()
            if self._playwright:
                self._playwright.stop()
        self._browser = self._playwright = self._page = None

    @property
    def page(self) -> Page:
        if self._page is None:
            raise RuntimeError("the browser session is not open")
        return self._page

    def _on_new_page(self, page: Page) -> None:
        self._page = page  # follow links that open a new tab

    def _filter(self, route: Route) -> None:
        url, method = route.request.url, route.request.method
        ruling = self._may_load(url, sends=method not in _READING)
        if ruling.allowed:
            route.continue_()
        elif "no-sending-during-a-harmless-step" in ruling.rules:
            self.blocked.append(f"{method} {url}")
            route.abort("aborted")  # leaves the page as it is
        else:
            self.blocked.append(url)
            route.abort("blockedbyclient")

    def _may_load(self, url: str, *, sends: bool = False) -> Ruling:
        facts = {
            "listed": self._allowlist.allows(url),
            "sends": sends,
            "may_send": self._may_send or not self.guard_sending,
        }
        return ENGINE.decide("load", facts)

    def start_trace(self) -> None:
        self.page.context.tracing.start(screenshots=True, snapshots=True)

    def stop_trace(self, path: Path) -> None:
        self.page.context.tracing.stop(path=path)

    # --- looking -------------------------------------------------------------------

    def goto(self, url: str) -> None:
        if not self._may_load(url).allowed:
            self.blocked.append(url)
            raise PermissionError(f"blocked: {url} is not on this run's allowlist")
        self.page.goto(url, wait_until="load")

    def observe(self) -> tuple[PageState, bytes]:
        """Return the page's state and a plain screenshot of the visible part."""
        for attempt in range(3):
            try:
                self._settle()
                page = self.page
                cdp = page.context.new_cdp_session(page)
                try:
                    elements, raw = scan(page, cdp, self._attr)
                finally:
                    cdp.detach()
                state = PageState(
                    url=page.url,
                    title=page.title(),
                    elements=tuple(elements),
                    errors=tuple(raw["errors"]),
                    text=raw["text"],
                    hidden_text=tuple(raw["hidden"]),
                    scroll_y=raw["scroll_y"],
                    scroll_max=raw["scroll_max"],
                )
                return state, page.screenshot(scale="css")
            except Error:
                if attempt == 2:  # the page kept navigating under us
                    raise
                self.page.wait_for_timeout(300)
        raise AssertionError("unreachable")

    def text_boxes(self) -> list[tuple[str, Box]]:
        """Every piece of visible text with its place, for masking stored screenshots."""
        found = self.page.evaluate(_TEXT_BOXES_JS)
        return [(text, Box(x=x, y=y, width=w, height=h)) for text, x, y, w, h in found]

    def _settle(self) -> None:
        self.page.wait_for_load_state("domcontentloaded")
        self.page.wait_for_timeout(100)

    # --- acting --------------------------------------------------------------------

    def execute(self, action: Action, *, may_send: bool = False) -> ActionResult:
        """Run one action. Problems come back as a result, so the agent can react."""
        self._may_send = may_send
        for attempt in range(3):
            try:
                result = self._perform(action)
                break
            except PermissionError as error:
                return ActionResult(ok=False, error=str(error))
            except Error as error:
                message = error.message.splitlines()[0]
                if attempt < 2 and any(sign in message.lower() for sign in _GONE):
                    self.page.wait_for_timeout(200)
                    continue
                return ActionResult(ok=False, error=message)
        # Redirects skip the request filter, so the landing address is checked as well.
        if not (self.page.url.startswith("chrome-") or self._may_load(self.page.url).allowed):
            blocked = self.page.url
            self.blocked.append(blocked)
            self.page.goto("about:blank")
            return ActionResult(ok=False, error=f"blocked: landed on {blocked}")
        return result

    def _perform(self, action: Action) -> ActionResult:
        match action:
            case Click(element_id=None, x=int(x), y=int(y)):
                self.page.mouse.click(x, y)
            case Click(element_id=int(element_id)):
                return self._click(element_id)
            case Type():
                return self._type(action)
            case Select():
                return self._select(action)
            case Upload():
                return self._upload(action)
            case Scroll(direction=direction):
                step = 600 if direction == "down" else -600
                self.page.evaluate("(y) => window.scrollBy(0, y)", step)
            case Navigate(url=url):
                self.goto(url)
            case Wait(ms=ms):
                self.page.wait_for_timeout(ms)
            case AskHuman() | Finish() | UseSkill():
                pass  # handled by the agent loop, not by the browser
        return ActionResult(ok=True)

    def _find(self, element_id: int) -> Locator | None:
        found = self.page.locator(f'[{self._attr}="{element_id}"]')
        return found if found.count() == 1 else None

    def _click(self, element_id: int) -> ActionResult:
        target = self._find(element_id)
        if target is None:
            return _missing(element_id)
        if not target.is_visible() and target.evaluate("e => !!e.labels?.length"):
            target = target.locator("xpath=ancestor::label").or_(
                self.page.locator(f'label[for="{target.get_attribute("id")}"]')
            )
            target = target.first
        target.click()
        return ActionResult(ok=True)

    def _type(self, action: Type) -> ActionResult:
        target = self._find(action.element_id)
        if target is None:
            return _missing(action.element_id)
        if (target.get_attribute("type") or "") in _PICKER_TYPES:
            target.fill(action.text)
        else:
            target.click()
            target.fill("")
            target.press_sequentially(action.text, delay=self._key_delay)
        secret = target.get_attribute("type") == "password"
        value = None if secret else target.evaluate("e => e.value ?? e.innerText")
        return ActionResult(ok=True, value_after=value)

    def _upload(self, action: Upload) -> ActionResult:
        target = self._find(action.element_id)
        if target is None:
            return _missing(action.element_id)
        if target.get_attribute("type") != "file":
            return ActionResult(ok=False, error="not a file field")
        if not ENGINE.decide("attach", {"named": action.file in self.files}).allowed:
            known = ", ".join(self.files) or "none"
            return ActionResult(ok=False, error=f"no file {action.file!r}; available: {known}")
        target.set_input_files(self.files[action.file])
        return ActionResult(ok=True, value_after=target.evaluate("e => e.files[0]?.name ?? ''"))

    def _select(self, action: Select) -> ActionResult:
        target = self._find(action.element_id)
        if target is None:
            return _missing(action.element_id)
        if target.evaluate("e => e.tagName") != "SELECT":
            return ActionResult(ok=False, error="not a dropdown; click it instead")
        labels: list[str] = target.evaluate("e => [...e.options].map(o => o.textContent.trim())")
        if action.option not in labels:
            return ActionResult(
                ok=False, error=f"no option {action.option!r}; available: {' | '.join(labels)}"
            )
        target.select_option(index=labels.index(action.option))
        value = target.evaluate("e => e.selectedOptions[0]?.textContent.trim() ?? ''")
        return ActionResult(ok=True, value_after=value)


def _missing(element_id: int) -> ActionResult:
    return ActionResult(ok=False, error=f"element {element_id} is not on the page")
