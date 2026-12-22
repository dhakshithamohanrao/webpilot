"""Reads the page: our DOM scan, corrected by Chromium's own accessibility tree."""

from __future__ import annotations

from importlib.resources import files
from typing import Any

from playwright.sync_api import CDPSession, Error, Page

from webpilot.perception.elements import Element

_EXTRACT_JS = files("webpilot.perception").joinpath("extract.js").read_text(encoding="utf-8")
# Roles that say nothing useful, so the role from the DOM scan is kept.
_VAGUE_ROLES = {"", "generic", "none", "presentation", "LabelText", "StaticText"}
_RENAME = {"searchbox": "textbox", "spinbutton": "textbox", "PopUpButton": "combobox"}


def scan(page: Page, cdp: CDPSession, attr: str) -> tuple[list[Element], dict[str, Any]]:
    """Return the page's elements plus the raw scan (errors, text and scroll position)."""
    raw: dict[str, Any] = page.evaluate(_EXTRACT_JS, attr)
    names = _accessible_names(cdp, attr) if raw["elements"] else {}
    elements = []
    for item in raw["elements"]:
        role, name = names.get(item["id"], ("", ""))
        if role not in _VAGUE_ROLES:
            item["role"] = _RENAME.get(role, role)
        if item["input_type"] == "file":  # Chromium calls it a button named "no file chosen"
            item["role"], name = "file", ""
        if name:
            item["name"] = name[:200]
        elements.append(Element.model_validate(item))
    return elements, raw


def _accessible_names(cdp: CDPSession, attr: str) -> dict[int, tuple[str, str]]:
    try:
        document = cdp.send("DOM.getDocument", {"depth": -1})
        tree = cdp.send("Accessibility.getFullAXTree")
    except Error:
        return {}  # the DOM scan alone is still usable
    ids: dict[int, int] = {}
    stack = [document["root"]]
    while stack:
        node = stack.pop()
        flat = node.get("attributes", [])
        attributes = dict(zip(flat[::2], flat[1::2], strict=False))
        if attributes.get(attr, "").isdigit():
            ids[node["backendNodeId"]] = int(attributes[attr])
        stack.extend(node.get("children", []))
    found = {}
    for node in tree["nodes"]:
        element_id = ids.get(node.get("backendDOMNodeId", -1))
        if element_id is not None and not node.get("ignored"):
            role = str(node.get("role", {}).get("value", ""))
            name = " ".join(str(node.get("name", {}).get("value", "")).split())
            found[element_id] = (role, name)
    return found
