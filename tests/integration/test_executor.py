from __future__ import annotations

from tests.conftest import FIXTURES, Open
from webpilot.actions.executor import BrowserSession
from webpilot.actions.schema import Click, Navigate, Scroll, Select, Type, Wait
from webpilot.models.scripted import find


def text(session: BrowserSession) -> str:
    return session.observe()[0].text


def test_click(open_page: Open) -> None:
    session = open_page("button.html")
    page, _ = session.observe()
    assert session.execute(Click(element_id=find(page, "Los"), reason="r")).ok
    assert "geklickt" in text(session)
    assert not page.elements[2].enabled


def test_problems_are_reported_and_not_raised(open_page: Open) -> None:
    session = open_page("button.html")
    page, _ = session.observe()
    gone = session.execute(Click(element_id=99, reason="r"))
    assert (gone.ok, gone.error) == (False, "element 99 is not on the page")
    locked = session.execute(Click(element_id=find(page, "Gesperrt"), reason="r"))
    assert not locked.ok
    assert locked.error


def test_type_replaces_and_reports_what_the_field_holds(open_page: Open) -> None:
    session = open_page("text_input.html")
    page, _ = session.observe()

    def enter(label: str, value: str) -> str | None:
        result = session.execute(Type(element_id=find(page, label), text=value, reason="r"))
        assert result.ok, result.error
        return result.value_after

    assert enter("Name", "Jürgen Groß") == "Jürgen Groß"
    assert enter("Datum", "1996-03-14") == "1996-03-14"
    assert enter("Nur Ziffern", "12ab3") == "123"
    assert enter("Notiz", "zwei\nZeilen") == "zwei\nZeilen"
    assert enter("Kennwort", "neu") is None


def test_passwords_never_reach_the_page_state(open_page: Open) -> None:
    page, _ = open_page("text_input.html").observe()
    assert "geheim123" not in page.model_dump_json()
    assert page.elements[find(page, "Kennwort") - 1].value == "(hidden)"


def test_select(open_page: Open) -> None:
    session = open_page("select.html")
    page, _ = session.observe()
    number = find(page, "Marke", "combobox")
    result = session.execute(Select(element_id=number, option="Volkswagen", reason="r"))
    assert result.value_after == "Volkswagen"
    wrong = session.execute(Select(element_id=number, option="Audi", reason="r"))
    assert "available: Bitte wählen | Volkswagen | BMW" in (wrong.error or "")


def test_checkbox_and_hidden_radio(open_page: Open) -> None:
    session = open_page("checkbox.html")
    page, _ = session.observe()
    assert [e.checked for e in page.elements] == [False, False, False]
    for label in ("Garage", "Zweitfahrer nein"):
        result = session.execute(Click(element_id=find(page, label), reason="r"))
        assert result.ok, result.error
    assert [e.checked for e in session.observe()[0].elements] == [True, False, True]


def test_links_tabs_and_navigation(open_page: Open) -> None:
    session = open_page("page_one.html")
    page, _ = session.observe()
    assert session.execute(Click(element_id=find(page, "Zur zweiten"), reason="r")).ok
    assert session.observe()[0].title == "Seite zwei"
    session.execute(Navigate(url=(FIXTURES / "page_one.html").as_uri(), reason="r"))
    page, _ = session.observe()
    session.execute(Click(element_id=find(page, "Neuer Tab"), reason="r"))
    session.execute(Wait(ms=300, reason="r"))
    assert session.observe()[0].title == "Seite zwei"


def test_other_addresses_are_blocked_and_recorded(open_page: Open) -> None:
    session = open_page("page_one.html")
    page, _ = session.observe()
    session.execute(Click(element_id=find(page, "Nach draußen"), reason="r"))
    direct = session.execute(Navigate(url="https://example.org/", reason="r"))
    assert "allowlist" in (direct.error or "")
    assert session.blocked == ["http://example.com/", "https://example.org/"]


def test_scroll_brings_elements_into_view(open_page: Open) -> None:
    session = open_page("page_one.html")
    before, _ = session.observe()
    assert not before.elements[-1].in_viewport
    for _ in range(6):
        session.execute(Scroll(direction="down", reason="r"))
    after, _ = session.observe()
    assert after.elements[-1].in_viewport
    assert after.scroll_y == after.scroll_max


def test_pixels_when_there_are_no_elements(open_page: Open) -> None:
    session = open_page("canvas.html")
    assert session.observe()[0].mode == "pixels"
    session.execute(Click(x=60, y=90, reason="r"))
    assert text(session).startswith("60,90")
