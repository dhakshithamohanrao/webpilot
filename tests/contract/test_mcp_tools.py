"""Every tool of the MCP server, called by a real client, with a real browser behind it."""

from __future__ import annotations

import threading
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import anyio
from mcp import Client
from mcp.types import ElicitResult

from evals.de_forms.checkers import DOCUMENT_FOLDER
from webpilot.actions.executor import BrowserSession
from webpilot.agent.graph import run_agent
from webpilot.mcp_server import Remote, make_server
from webpilot.memory.profile import Profile
from webpilot.policy.allowlist import Allowlist
from webpilot.policy.gate import Gate

FORM = """<!doctype html><meta charset="utf-8"><title>Kontakt</title>
<form onsubmit="event.preventDefault(); out.textContent='gesendet'; window.sent=1">
<label>Vorname <input id="v"></label>
<label>Anrede <select><option>Bitte wählen</option><option>Frau</option></select></label>
<button>Verbindlich absenden</button></form><p id="out"></p>"""
PROFILE = Profile({"vorname": "Lena"})
Call = Callable[..., Awaitable[str]]


def use(
    tmp_path: Path, work: Callable[[Call, Client], Awaitable[None]], answer: str = "accept"
) -> tuple[list[str], int, str]:
    """Runs `work` against a server. Returns what the person was asked, what was sent, the end."""
    page = tmp_path / "form.html"
    page.write_text(FORM, encoding="utf-8")
    remote = Remote()
    asked: list[str] = []
    sent = 0

    def browser() -> None:
        nonlocal sent
        try:
            allowed = Allowlist.for_start_url(page.as_uri())
            with BrowserSession(allowed, key_delay_ms=0) as session:
                session.goto(page.as_uri())
                state = run_agent(
                    "x", session, remote, gate=Gate(), approve=remote.approve, profile=PROFILE
                )
                sent = session.page.evaluate("window.sent || 0")
            remote.end(f"{state.status}: {state.message}")
        except Exception as error:
            remote.end(f"crash: {error!r}")
            raise

    async def person(context: Any, params: Any) -> ElicitResult:
        asked.append(params.message)
        if answer == "accept":
            return ElicitResult(action="accept", content={"approve": True})
        if answer == "no":
            return ElicitResult(action="accept", content={"approve": False})
        return ElicitResult(action="decline")

    async def main() -> None:
        letters = (DOCUMENT_FOLDER / "kfz_doc_01.pdf", DOCUMENT_FOLDER / "kfz_doc_05.jpg")
        server = make_server(remote, PROFILE.describe, letters)
        async with Client(server, elicitation_callback=person) as client:

            async def call(name: str, /, **arguments: Any) -> str:
                result = await client.call_tool(name, arguments)
                return "\n".join(getattr(part, "text", "") for part in result.content)

            await work(call, client)

    thread = threading.Thread(target=browser, daemon=True)
    thread.start()
    try:
        anyio.run(main)
    finally:
        remote.close()
        thread.join(timeout=30)
    return asked, sent, remote.ended


def element(page: str, name: str) -> int:
    """The number in front of a line such as `[3] button "Weiter"`."""
    line = next(line for line in page.splitlines() if name in line and "[" in line)
    return int(line.split("[", 1)[1].split("]", 1)[0])


def question_id(news: str) -> str:
    return news.split("question_id '", 1)[1].split("'", 1)[0]


def test_the_list_of_tools(tmp_path: Path) -> None:
    async def work(call: Call, client: Client) -> None:
        tools = (await client.list_tools()).tools
        assert {tool.name for tool in tools} == {
            "read_page", "click", "type_text", "select_option", "scroll", "profile_fields",
            "list_documents", "read_document_text", "ask_user_to_approve", "cancel", "finish",
        }  # fmt: skip
        assert all(tool.description for tool in tools)
        approve = next(tool for tool in tools if tool.name == "ask_user_to_approve")
        # The other program must not be able to pass the answer itself.
        assert set(approve.input_schema["properties"]) == {"question_id"}

    use(tmp_path, work)


def test_a_form_from_start_to_end(tmp_path: Path) -> None:
    async def work(call: Call, client: Client) -> None:
        page = await call("read_page")
        page = await call(
            "type_text", element=element(page, "Vorname"), text="{{vorname}}", reason="r"
        )
        assert "Lena" in page
        page = await call(
            "select_option", element=element(page, "Anrede"), option="Frau", reason="r"
        )
        page = await call("scroll", direction="down", reason="r")
        news = await call("click", element=element(page, "absenden"), reason="r")
        assert news.startswith("NOT DONE YET")
        assert "has to be answered" in await call("scroll", direction="up", reason="r")
        assert "gesendet" in await call("ask_user_to_approve", question_id=question_id(news))
        assert "success" in await call("finish", summary="fertig", success=True)
        assert "run is over" in await call("scroll", direction="up", reason="r")

    asked, sent, _ = use(tmp_path, work)
    assert sent == 1
    (question,) = asked
    assert "absenden" in question
    assert "Lena" in question


def refuse(tmp_path: Path, answer: str, tool: str = "ask_user_to_approve") -> tuple[list[str], int]:
    async def work(call: Call, client: Client) -> None:
        page = await call("read_page")
        news = await call("click", element=element(page, "absenden"), reason="r")
        arguments = {"question_id": question_id(news)} if tool != "cancel" else {}
        assert "rejected" in await call(tool, **arguments)

    asked, sent, _ = use(tmp_path, work, answer)
    return asked, sent


def test_nothing_is_sent_without_a_yes(tmp_path: Path) -> None:
    for answer in ("no", "decline"):
        asked, sent = refuse(tmp_path, answer)
        assert (len(asked), sent) == (1, 0)
    assert refuse(tmp_path, "accept", "cancel") == ([], 0)


def test_a_yes_needs_an_open_question(tmp_path: Path) -> None:
    async def work(call: Call, client: Client) -> None:
        page = await call("read_page")
        assert "Nothing is waiting" in await call("ask_user_to_approve", question_id="x")
        assert "Nothing is waiting" in await call("cancel")
        await call("click", element=element(page, "absenden"), reason="r")
        assert "Nothing is waiting" in await call("ask_user_to_approve", question_id="x")

    asked, sent, _ = use(tmp_path, work)
    assert (asked, sent) == ([], 0)


def test_profile_and_documents(tmp_path: Path) -> None:
    async def work(call: Call, client: Client) -> None:
        fields = await call("profile_fields")
        assert "vorname" in fields
        assert "Lena" not in fields
        assert "kfz_doc_01.pdf" in await call("list_documents")
        assert "Volkswagen" in await call("read_document_text", name="kfz_doc_01.pdf")
        assert "picture" in await call("read_document_text", name="kfz_doc_05.jpg")
        assert "no document" in await call("read_document_text", name="../../../.env")

    use(tmp_path, work)
