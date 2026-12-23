from __future__ import annotations

from pathlib import Path

from tests.conftest import Open
from webpilot.actions.schema import Upload


def test_only_named_files_can_be_uploaded(open_page: Open, tmp_path: Path) -> None:
    allowed, other = tmp_path / "nachweis.pdf", tmp_path / "privat.pdf"
    for file in (allowed, other):
        file.write_bytes(b"%PDF-1.4")
    session = open_page("button.html")
    session.files = {allowed.name: allowed}
    session.page.set_content(
        "<label>Nachweis (PDF) <input type=file></label><button>Weiter</button>"
    )
    page = session.observe()[0]
    field, button = page.elements
    assert (field.role, field.name) == ("file", "Nachweis (PDF)")

    for wrong in (other.name, str(other), f"../{other.name}"):
        result = session.execute(Upload(element_id=field.id, file=wrong, reason="r"))
        assert not result.ok
        assert "nachweis.pdf" in (result.error or "")
    not_a_file = session.execute(Upload(element_id=button.id, file=allowed.name, reason="r"))
    assert not not_a_file.ok
    assert session.page.evaluate("document.querySelector('input').files.length") == 0

    result = session.execute(Upload(element_id=field.id, file=allowed.name, reason="r"))
    assert (result.ok, result.value_after) == (True, allowed.name)
    assert session.observe()[0].elements[0].value == allowed.name
