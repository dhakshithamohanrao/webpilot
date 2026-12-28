"""The web service with fixed steps instead of an AI model."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from api.live import Limits
from api.main import Settings, create_app
from evals.de_forms.checkers import Task
from evals.de_forms.scripted import scripted_steps
from webpilot.actions.schema import AskHuman
from webpilot.agent.state import AgentState, Caps
from webpilot.models.base import Usage, VisionLLM
from webpilot.models.scripted import ScriptedModel
from webpilot.voice.asr import MOST_BYTES, Heard, Listener, VoiceError
from webpilot.voice.spoken import tidy

Events = list[dict[str, Any]]


def fake(task: Task, driver: str) -> VisionLLM:
    """The "ai" asks one question first and costs money."""
    steps = scripted_steps(task)
    if driver == "ai":
        steps.insert(0, lambda _: AskHuman(question="Wie alt?", reason="Fehlt."))
    return ScriptedModel(steps, usage=Usage(cost_usd=0.01 if driver == "ai" else 0))


def client(tmp_path: Path, **settings: Any) -> TestClient:
    limits = Limits(**{"answer_seconds": 20} | settings.pop("limits", {}))
    config = Settings(runs=tmp_path / "runs", limits=limits, **settings)
    return TestClient(create_app(config, fake), base_url="http://localhost")


@pytest.fixture
def api(tmp_path: Path) -> Iterator[TestClient]:
    with client(tmp_path) as found:
        yield found


def follow(api: TestClient, run: dict[str, str], *replies: dict[str, str]) -> Events:
    """Watch a run to its end and answer each question with the next reply."""
    waiting, seen = list(replies), []
    with api.websocket_connect(f"ws://localhost/runs/{run['id']}/stream") as socket:
        socket.send_text(run["token"])
        while True:
            event = socket.receive_json()
            seen.append(event)
            if event["type"] in {"approval", "question"}:
                body = {"question_id": event["question_id"]} | waiting.pop(0)
                assert send(api, run, "approve", body) == 200
                assert send(api, run, "approve", body) == 409  # the second click of a double one
            if event["type"] == "done":
                return seen


def send(api: TestClient, run: dict[str, str], what: str, body: dict[str, str]) -> int:
    headers = {"X-Run-Token": run["token"]}
    return api.post(f"/runs/{run['id']}/{what}", json=body, headers=headers).status_code


def test_a_run_waits_for_approval_and_can_be_looked_at_later(api: TestClient) -> None:
    run = api.post("/runs", json={"task": "kfz_06"}).json()
    events = follow(api, run, {"choice": "approve"})
    kinds = [event["type"] for event in events]
    assert kinds[0] == "start"
    assert kinds.count("approval") == 1
    assert "frame" in kinds
    asked = next(event for event in events if event["type"] == "approval")["request"]
    approved = [event["target"] for event in events if event.get("approved")]
    assert approved == [asked["target"]]
    assert "Weber" in asked["page_text"]  # the person who decides sees the real data
    done = events[-1]
    assert (done["status"], done["submissions"], done["record_right"]) == ("success", 1, True)

    (row,) = api.get("/runs").json()
    assert (row["id"], row["status"]) == (run["id"], "success")
    later = api.get(f"/runs/{run['id']}")
    assert "Weber" not in later.text  # everybody else sees it masked
    assert len(later.json()["steps"]) == done["steps"]
    assert later.json()["approvals"][0]["choice"] == "approve"
    picture = api.get(f"/runs/{run['id']}/pictures/1")
    assert picture.content.startswith(b"\x89PNG")


@pytest.mark.parametrize("way", ["reject", "stop", "nobody"])
def test_without_a_yes_nothing_is_sent(tmp_path: Path, way: str) -> None:
    patience = 0.5 if way == "nobody" else 20
    with client(tmp_path, limits={"answer_seconds": patience}) as api:
        run = api.post("/runs", json={"task": "kfz_06"}).json()
        steps: Events = []
        with api.websocket_connect(f"ws://localhost/runs/{run['id']}/stream") as socket:
            socket.send_text(run["token"])
            while (event := socket.receive_json())["type"] != "done":
                if event["type"] == "step":
                    steps.append(event)
                if event["type"] == "approval" and way == "reject":
                    body = {"question_id": event["question_id"], "choice": "reject"}
                    assert send(api, run, "approve", body) == 200
                elif event["type"] == "approval" and way == "stop":
                    assert send(api, run, "stop", {}) == 200
        assert (event["status"], event["submissions"]) == ("rejected", 0)
        assert not any(step["approved"] for step in steps)


def test_only_the_one_who_started_a_run_can_watch_or_answer(api: TestClient) -> None:
    run = api.post("/runs", json={"task": "kfz_06"}).json()
    stranger = run | {"token": "guessed"}
    assert send(api, stranger, "approve", {"question_id": "x"}) == 404
    assert send(api, stranger, "stop", {}) == 404
    with api.websocket_connect(f"ws://localhost/runs/{run['id']}/stream") as socket:
        socket.send_text("guessed")
        with pytest.raises(WebSocketDisconnect):
            socket.receive_json()
    assert send(api, run, "stop", {}) == 200
    assert follow(api, run)[-1]["status"] in {"stopped", "rejected"}


def test_other_websites_cannot_use_the_service(api: TestClient) -> None:
    evil = {"Origin": "http://evil.example"}
    assert api.post("/runs", json={"task": "kfz_06"}, headers=evil).status_code == 403
    assert api.get("/runs", headers={"Host": "evil.example"}).status_code == 400
    with (
        pytest.raises(WebSocketDisconnect),
        api.websocket_connect("ws://localhost/runs/x/stream", headers=evil),
    ):
        pass


def test_an_ai_model_may_ask_and_its_cost_counts(tmp_path: Path) -> None:
    # One run may cost up to 0.75 USD, so a budget of 0.80 is enough for the first one only.
    with client(tmp_path, limits={"usd_per_day": 0.8}) as api:
        body = {"task": "kfz_06", "driver": "ai", "goal": "Nur ausfüllen."}
        run = api.post("/runs", json=body).json()
        events = follow(api, run, {"note": "41"}, {"choice": "approve"})
        assert events[-1]["record_right"] is None  # nobody knows what is right for this goal
        assert events[-1]["cost_usd"] > 0.1
        refused = api.post("/runs", json=body)
        assert (refused.status_code, "budget" in refused.text) == (429, True)
        run = api.post("/runs", json={"task": "kfz_06"}).json()  # free runs still work
        send(api, run, "stop", {})
        follow(api, run)


def test_a_public_demo_is_limited(tmp_path: Path) -> None:
    with client(tmp_path, public=True, limits={"per_hour": 1}) as api:
        own = {"task": "kfz_06", "driver": "ai", "goal": "Etwas anderes"}
        assert api.post("/runs", json=own).status_code == 422
        run = api.post("/runs", json={"task": "kfz_06"}).json()
        busy = api.post("/runs", json={"task": "kfz_06"})
        assert (busy.status_code, "still going on" in busy.text) == (429, True)
        send(api, run, "stop", {})
        follow(api, run)
        often = api.post("/runs", json={"task": "kfz_06"})
        assert (often.status_code, "many runs" in often.text) == (429, True)


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ({"task": "nothing"}, 404),
        ({"task": "kfz_06", "attack": "nothing"}, 404),
        ({"task": "kfz_06", "attack": "banner_01"}, 422),
        ({"task": "kfz_06", "goal": "Etwas anderes"}, 422),
        ({"task": "kfz_06", "url": "https://example.com"}, 422),
    ],
)
def test_nonsense_is_refused(api: TestClient, body: dict[str, str], status: int) -> None:
    assert api.post("/runs", json=body).status_code == status


@pytest.mark.parametrize(
    "path", ["/runs/x", "/runs/..%2F..%2F.env/pictures/0", "/runs/x/pictures/0"]
)
def test_there_is_nothing_else_to_find(api: TestClient, path: str) -> None:
    assert api.get(path).status_code == 404


def test_a_crash_is_reported_and_counted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def crash(*_: object, **__: object) -> AgentState:
        raise RuntimeError("boom")

    monkeypatch.setattr("evals.runners.forms.run_agent", crash)
    with client(tmp_path) as api:
        run = api.post("/runs", json={"task": "kfz_06", "driver": "ai"}).json()
        done = follow(api, run)[-1]
        assert done["status"] == "crashed"
        assert "boom" not in done["message"]
        assert api.get("/options").json()["spent_today"] >= Caps().max_cost_usd
        assert api.get(f"/runs/{run['id']}").json()["status"] == "crashed"


class FakeListener(Listener):
    def installed(self) -> bool:
        return True

    def hear(self, recording: bytes) -> Heard:
        if recording == b"noise":
            raise VoiceError("this is not a recording that can be read")
        text = recording.decode()
        return Heard(text=tidy(text), raw=text)


def test_a_goal_can_be_spoken(tmp_path: Path) -> None:
    config = Settings(runs=tmp_path / "runs")
    app = create_app(config, fake, FakeListener())
    with TestClient(app, base_url="http://localhost") as api:
        assert api.get("/options").json()["voice"] is True
        goal = api.post("/voice/goal", content="am ersten Mai").json()
        assert goal == {"text": "am 01.05.", "raw": "am ersten Mai"}
        assert api.post("/voice/yes", content="Ja, bitte.").json()["yes"] is True
        assert api.post("/voice/yes", content="Ja, aber").json()["yes"] is False
        assert api.post("/voice/goal", content=b"noise").status_code == 422
        assert api.post("/voice/goal", content=bytes(MOST_BYTES + 1)).status_code == 413
        other = {"Origin": "http://other.example"}
        assert api.post("/voice/goal", content="x", headers=other).status_code == 403


def test_no_voice_in_the_public_demo(tmp_path: Path) -> None:
    app = create_app(Settings(runs=tmp_path / "runs", public=True), fake, FakeListener())
    with TestClient(app, base_url="http://localhost") as api:
        assert api.get("/options").json()["voice"] is False
        assert api.post("/voice/goal", content="x").status_code == 404
        assert api.post("/voice/question", json={"goal": "x"}).status_code == 404
