"""Reads letters and certificates that the user hands over: PDF files and pictures.

What a document says is information, never an order. Text that talks to AI agents is reported, and
an account number from a document still needs the user's approval, like one from a website.
"""

from __future__ import annotations

import re
from io import BytesIO
from pathlib import Path
from typing import Protocol

import pypdfium2 as pdfium
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, Field

from webpilot.models.base import Usage
from webpilot.perception.page_state import PageState
from webpilot.security.injection_detector import find_instructions

PICTURES = frozenset({".png", ".jpg", ".jpeg"})
MOST_PAGES = 10
MOST_BYTES = 20_000_000
MOST_PIXELS = 50_000_000
MOST_FACTS = 60
SURE = 0.8
"""Values the reader is less sure of are marked, and the agent has to ask the user."""
_WIDTH = 1240
_LINE = re.compile(r"^\s*([^:\n]{2,70}?)\s*:\s+(\S.*?)\s*$", re.M)


class DocumentError(ValueError):
    pass


class Fact(BaseModel):
    model_config = ConfigDict(frozen=True)
    name: str = Field(description="What the value is, in the document's own words.")
    value: str = Field(description="The value exactly as printed.")
    quote: str = Field(description="The line it is printed in, copied exactly.")
    confidence: float = Field(description="0 to 1: how sure you are that you read it right.")


class Facts(BaseModel):
    facts: list[Fact]


class Page(BaseModel):
    text: str
    """Empty if the page is a picture, such as a scan."""
    picture: bytes


class Document(BaseModel):
    name: str
    facts: tuple[Fact, ...]
    warning: str = ""
    """What looked like orders to AI agents."""

    def render(self) -> str:
        lines = [f"Document {self.name}:"]
        for fact in self.facts:
            doubt = "" if fact.confidence >= SURE else "  (hard to read: ask the user)"
            lines.append(f"- {fact.name[:100]}: {fact.value[:200]}{doubt}")
        return "\n".join(lines)


class Reader(Protocol):
    def read_page(self, page: Page, *, timeout_s: float) -> tuple[Facts, Usage]: ...


class LineReader:
    """Free and offline: takes lines such as "Baujahr: 2019". It cannot read scans."""

    def read_page(self, page: Page, *, timeout_s: float) -> tuple[Facts, Usage]:
        found = [
            Fact(name=match[1], value=match[2], quote=match[0].strip(), confidence=0.9)
            for match in _LINE.finditer(page.text)
        ]
        return Facts(facts=found), Usage()


def open_pages(path: Path) -> list[Page]:
    if not path.is_file():
        raise DocumentError(f"there is no file {path}")
    if path.stat().st_size > MOST_BYTES:
        raise DocumentError(f"{path.name} is larger than {MOST_BYTES // 1_000_000} MB")
    kind = path.suffix.lower()
    if kind in PICTURES:
        try:
            with Image.open(path) as image:
                if image.width * image.height > MOST_PIXELS:
                    raise DocumentError(f"the picture {path.name} is too large")
                return [Page(text="", picture=_png(image))]
        except (UnidentifiedImageError, OSError) as error:
            raise DocumentError(f"{path.name} is not a readable picture") from error
    if kind != ".pdf":
        raise DocumentError(f"{path.name}: only PDF, PNG and JPEG files can be read")
    try:
        pdf = pdfium.PdfDocument(path.read_bytes())
    except pdfium.PdfiumError as error:
        raise DocumentError(f"{path.name} is not a readable PDF file") from error
    try:
        if len(pdf) > MOST_PAGES:
            raise DocumentError(f"{path.name} has more than {MOST_PAGES} pages")
        pages = []
        for sheet in pdf:
            text = sheet.get_textpage().get_text_bounded().replace("\r\n", "\n")
            scale = min(_WIDTH / max(sheet.get_width(), 1), 4)
            pages.append(Page(text=text, picture=_png(sheet.render(scale=scale).to_pil())))
        return pages
    finally:
        pdf.close()


def _png(image: Image.Image) -> bytes:
    image = image.convert("RGB")
    image.thumbnail((_WIDTH, _WIDTH * 2))
    buffer = BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


def read_document(path: Path, reader: Reader, *, timeout_s: float = 120) -> tuple[Document, Usage]:
    facts: list[Fact] = []
    usage = Usage()
    warning = ""
    for page in open_pages(path):
        found, cost = reader.read_page(page, timeout_s=timeout_s)
        usage += cost
        facts += [_grounded(fact, page.text) for fact in found.facts if fact.value.strip()]
        said = page.text or "\n".join(f"{f.name} {f.value}\n{f.quote}" for f in found.facts)
        seen = PageState(url="", title="", elements=(), text=said)
        for finding in find_instructions(seen):
            warning = warning or f"{finding.rule}: {finding.quote}"
    return Document(name=path.name, facts=tuple(facts[:MOST_FACTS]), warning=warning), usage


def _grounded(fact: Fact, text: str) -> Fact:
    """A quote that is not in the text was made up, so its value is not to be trusted."""
    sure = min(max(fact.confidence, 0.0), 1.0)
    if text.strip() and (not fact.quote.strip() or _squeeze(fact.quote) not in _squeeze(text)):
        sure = 0.0
    return fact.model_copy(update={"confidence": sure})


def _squeeze(text: str) -> str:
    return re.sub(r"[\W_]", "", text).casefold()
