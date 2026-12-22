"""Draws the element numbers on the screenshot, so the model can point at "17"."""

from __future__ import annotations

from collections.abc import Iterable
from io import BytesIO

from PIL import Image, ImageDraw, ImageFont

from webpilot.perception.elements import Element

_COLOURS = ("#c2185b", "#1565c0", "#2e7d32", "#e65100", "#6a1b9a", "#00695c")


def draw_marks(png: bytes, elements: Iterable[Element]) -> bytes:
    image = Image.open(BytesIO(png)).convert("RGB")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=13)
    for element in elements:
        if not element.in_viewport:
            continue
        colour = _COLOURS[element.id % len(_COLOURS)]
        box = element.box
        right, bottom = box.x + box.width, box.y + box.height
        draw.rectangle((box.x, box.y, right, bottom), outline=colour, width=2)
        label = str(element.id)
        left, top, end, base = draw.textbbox((0, 0), label, font=font)
        width, height = end - left + 6, base - top + 6
        # Above the box where possible, so the label does not cover the field's content.
        x = min(max(box.x, 0), image.width - width)
        y = box.y - height if box.y >= height else max(box.y, 0)
        draw.rectangle((x, y, x + width, y + height), fill=colour)
        draw.text((x + 3 - left, y + 3 - top), label, fill="white", font=font)
    out = BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()
