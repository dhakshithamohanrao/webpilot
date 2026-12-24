"""Turns docs/report.md into docs/report.pdf.

uv run --with markdown python scripts/build_report.py
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import markdown  # type: ignore[import-untyped, import-not-found, unused-ignore]
from playwright.sync_api import sync_playwright

from webpilot.actions.executor import _LOCAL_BROWSERS

DOCS = Path(__file__).parents[1] / "docs"
ONLINE = "https://github.com/dhakshithamohanrao/webpilot/blob/main/docs/"
STYLE = """
body { font: 10.5pt/1.5 "Segoe UI", system-ui, sans-serif; color: #1b222c; }
h1 { font-size: 20pt; line-height: 1.25; margin: 0 0 6pt; }
h2 { font-size: 14pt; margin: 20pt 0 6pt; } h3 { font-size: 11.5pt; margin: 14pt 0 4pt; }
h2, h3 { break-after: avoid; } p, li { orphans: 3; widows: 3; }
a { color: #1f5fae; text-decoration: none; }
img { display: block; max-width: 100%; max-height: 8.5cm; margin: 8pt auto; }
img, table, pre { break-inside: avoid; }
table { border-collapse: collapse; width: 100%; font-size: 9pt; margin: 8pt 0; }
th, td { border: 1px solid #c5ccd6; padding: 4pt 6pt; text-align: left; vertical-align: top; }
th { background: #eef1f5; }
code { font: 9pt Consolas, monospace; } pre { background: #eef1f5; padding: 8pt; }
"""


def main() -> None:
    if _LOCAL_BROWSERS.is_dir():
        os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(_LOCAL_BROWSERS))
    text = (DOCS / "report.md").read_text(encoding="utf-8")
    body = markdown.markdown(text, extensions=["tables", "fenced_code", "sane_lists"])
    body = re.sub(r'href="(?!https?:)', f'href="{ONLINE}', body)
    page_file = DOCS / "report.tmp.html"
    page_file.write_text(
        f'<!doctype html><html lang="en"><meta charset="utf-8"><title>WebPilot report</title>'
        f"<style>{STYLE}</style>{body}</html>",
        encoding="utf-8",
    )
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page()
            page.goto(page_file.as_uri())
            page.pdf(
                path=DOCS / "report.pdf",
                format="A4",
                print_background=True,
                margin={"top": "2cm", "bottom": "2cm", "left": "2.2cm", "right": "2.2cm"},
                display_header_footer=True,
                header_template="<span></span>",
                footer_template='<div style="font-size:8pt;width:100%;text-align:center">'
                '<span class="pageNumber"></span></div>',
            )
            browser.close()
    finally:
        page_file.unlink()


if __name__ == "__main__":
    main()
