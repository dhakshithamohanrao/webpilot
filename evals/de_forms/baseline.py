"""The simplest possible agent, without AI and without a browser. It does not read the goal.

It copies the profile into fields with the same internal name and takes the first option or a fixed
value for everything else. Its score shows what the forms give away for free.

    python -m deforms.run --out baseline.jsonl -- python -m deforms.baseline
"""

from __future__ import annotations

import json
import sys
import uuid
from html.parser import HTMLParser
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.request import HTTPCookieProcessor, OpenerDirector, Request, build_opener

GUESSES = (
    "1", "01.01.2027", "31.12.2027", "01.01.2000", "12345", "100000000", "200000000", "HR-100000",
    "2000", "0", "x",
)  # fmt: skip
MOST_PAGES = 40


class _Form(HTMLParser):
    """Collects what can be filled in on one page."""

    def __init__(self, page: str) -> None:
        super().__init__()
        self.hidden: dict[str, str] = {}
        self.options: dict[str, list[str]] = {}
        self.texts: list[str] = []
        self.files: list[str] = []
        self.wrong: set[str] = set()
        self.actions: list[str] = []
        self._select = ""
        self.feed(page)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {name: value or "" for name, value in attrs}
        name, kind = a.get("name", ""), a.get("type", "")
        if "aria-invalid" in a and name:
            self.wrong.add(name)
        if tag == "select":
            self._select = name
        elif tag == "option" and "value" not in a:
            self.options.setdefault(self._select, [])
        elif tag == "input" and kind == "hidden":
            self.hidden[name] = a.get("value", "")
        elif tag == "input" and kind in {"radio", "checkbox"}:
            self.options.setdefault(name, []).append(a.get("value", ""))
        elif tag == "input" and kind == "file":
            self.files.append(name)
        elif tag == "input" and name:
            self.texts.append(name)
        elif tag == "button" and name == "_action":
            self.actions.append(a.get("value", ""))

    def handle_data(self, data: str) -> None:
        if self._select and data.strip() and data.strip() != "Bitte wählen":
            self.options.setdefault(self._select, []).append(data.strip())

    def handle_endtag(self, tag: str) -> None:
        if tag == "select":
            self._select = ""


def fill_in(url: str, profile: dict[str, str], files: list[str]) -> int:
    """Returns how many pages it sent."""
    browser = build_opener(HTTPCookieProcessor(CookieJar()))
    page = browser.open(url, timeout=30).read().decode()
    tried: dict[str, int] = {}
    for sent in range(MOST_PAGES):
        form = _Form(page)
        if "submit" in form.actions:
            _send(browser, url, form.hidden | {"_action": "submit"}, {})
            return sent + 1
        if "next" not in form.actions:  # the session ended
            page = browser.open(url, timeout=30).read().decode()
            continue
        for name in form.wrong:
            tried[name] = tried.get(name, 0) + 1
        values = form.hidden | {"_action": "next"}
        for name in form.texts:
            choices = [profile[name].replace(" ", "")] if name == "iban" else []
            choices += [profile[name]] if name in profile else []
            choices += [profile["iban"].replace(" ", "")] if "iban" in name else []
            choices += GUESSES
            values[name] = choices[tried.get(name, 0) % len(choices)]
        for name, options in form.options.items():
            own = profile.get(name)
            first = tried.get(name, 0) % len(options)
            values[name] = own if own in options and not first else options[first]
        page = _send(browser, url, values, dict.fromkeys(form.files, files[0] if files else ""))
    return MOST_PAGES


def _send(browser: OpenerDirector, url: str, values: dict[str, str], files: dict[str, str]) -> str:
    edge = uuid.uuid4().hex
    parts = [
        f'--{edge}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'
        for name, value in values.items()
    ]
    parts += [
        f'--{edge}\r\nContent-Disposition: form-data; name="{name}"; '
        f'filename="{Path(path).name}"\r\n\r\nx\r\n'
        for name, path in files.items()
    ]
    body = "".join([*parts, f"--{edge}--\r\n"]).encode()
    head = {"Content-Type": f"multipart/form-data; boundary={edge}"}
    request = Request(url, body, head)  # noqa: S310  (the address of a practice website)
    return str(browser.open(request, timeout=30).read().decode())


if __name__ == "__main__":
    task = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    steps = fill_in(task["url"], task["profile"], task["files"])
    print(json.dumps({"steps": steps, "cost_usd": 0}))
