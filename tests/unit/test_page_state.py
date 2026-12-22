from __future__ import annotations

from io import BytesIO

from PIL import Image

from webpilot.perception.elements import Box, Element
from webpilot.perception.page_state import PageState, estimate_tokens
from webpilot.perception.set_of_marks import draw_marks

BOX = Box(x=50, y=50, width=100, height=30)


def element(number: int, **kwargs: object) -> Element:
    base: dict[str, object] = {
        "id": number, "tag": "input", "role": "textbox", "name": f"Feld {number}", "box": BOX,
    }  # fmt: skip
    return Element.model_validate(base | kwargs)


def state(*elements: Element, **kwargs: object) -> PageState:
    base: dict[str, object] = {"url": "http://localhost/", "title": "T", "elements": elements}
    return PageState.model_validate(base | kwargs)


def test_the_budget_holds_even_for_huge_pages() -> None:
    page = state(*(element(i) for i in range(1, 2000)), text="Wort " * 20_000)
    for budget in (300, 3_000):
        assert estimate_tokens(page.render(budget)) <= budget


def test_visible_fields_are_kept_first_and_shown_in_page_order() -> None:
    link = {"tag": "a", "role": "link"}
    page = state(
        *(element(i, **link) for i in range(1, 200)),
        element(200),
        element(201, in_viewport=False),
    )
    text = page.render(400)
    assert "[200] textbox" in text
    assert "[201]" not in text
    assert text.index("[1] link") < text.index("[200] textbox")
    assert "more elements not listed" in text


def test_errors_and_flags_are_visible_to_the_model() -> None:
    page = state(element(1, value="8033", required=True, invalid=True), errors=("Ungültige PLZ",))
    assert "ERROR SHOWN: Ungültige PLZ" in page.render()
    assert '[1] textbox "Feld 1" value="8033" required INVALID' in page.render()


def test_a_page_without_elements_switches_to_pixels() -> None:
    assert state().mode == "pixels"
    assert "pixel position" in state().render()
    assert state(element(1)).mode == "elements"


def test_marks_are_drawn_only_around_visible_elements() -> None:
    blank = BytesIO()
    Image.new("RGB", (300, 200), "white").save(blank, format="PNG")
    marked = draw_marks(blank.getvalue(), [element(7)])
    image = Image.open(BytesIO(marked))
    assert image.size == (300, 200)
    assert image.getpixel((50, 65)) != (255, 255, 255)
    assert image.getpixel((100, 65)) == (255, 255, 255)  # the content stays readable
    hidden = draw_marks(blank.getvalue(), [element(7, in_viewport=False)])
    assert Image.open(BytesIO(hidden)).convert("L").getextrema() == (255, 255)
