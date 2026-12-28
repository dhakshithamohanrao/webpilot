"""The web service. `python -m api` starts it on this computer.

It only ever works on the practice sites, which run inside this program.
"""

from __future__ import annotations

import asyncio
import mimetypes
import os
import re
import secrets
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from fastapi import (
    FastAPI,
    Header,
    HTTPException,
    Request,
    Response,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from api.live import Limits, LiveRun, Refused, Runs
from evals.de_forms.checkers import Task, load_tasks
from evals.de_forms.portals import PORTALS
from evals.de_forms.scripted import scripted_steps
from evals.redteam.attacks import load_attacks
from webpilot.models.base import VisionLLM
from webpilot.models.choose import choose_model, provider
from webpilot.models.scripted import ScriptedModel
from webpilot.policy.gate import Answer
from webpilot.runs import purge
from webpilot.storage.audit import Approval, AuditLog, Run, Step, database_url
from webpilot.voice.asr import MOST_BYTES, Heard, Listener, VoiceError
from webpilot.voice.confirm import can_speak, question, speak
from webpilot.voice.spoken import is_yes

STATIC = Path(__file__).parent / "static"
_RUN_ID = re.compile(r"\d{8}-\d{6}-[0-9a-f]{6}")
mimetypes.add_type("text/javascript", ".js")  # some Windows computers say text/plain
_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data:; media-src 'self' blob:; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-cache",
}


class Settings(BaseModel):
    runs: Path = Path("runs") / "web"
    public: bool = False
    """For a demo on the internet: only ready-made goals, because the history is open to all."""
    hosts: tuple[str, ...] = ("localhost", "127.0.0.1")
    limits: Limits = Limits()

    @classmethod
    def from_environment(cls) -> Settings:
        public = os.environ.get("WEBPILOT_PUBLIC") == "1"
        limits = Limits(
            per_hour=int(os.environ.get("WEBPILOT_RUNS_PER_HOUR", "5" if public else "1000")),
            usd_per_day=float(os.environ.get("WEBPILOT_USD_PER_DAY", "1")),
            answer_seconds=120 if public else 600,
        )
        hosts = tuple(filter(None, os.environ.get("WEBPILOT_HOSTS", "").split(",")))
        runs = Path(os.environ.get("WEBPILOT_RUNS", str(cls().runs)))
        return cls(runs=runs, public=public, hosts=(*cls().hosts, *hosts), limits=limits)


class NewRun(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task: str
    driver: Literal["fixed", "ai"] = "fixed"
    goal: str = Field(default="", max_length=2_000)
    """Something else than the task's own goal. Only with an AI model."""
    attack: str = ""


class Reply(BaseModel):
    """The answer to an approval request or to a question of the agent."""

    model_config = ConfigDict(extra="forbid")
    question_id: str
    choice: Literal["approve", "edit", "reject"] = "approve"
    note: str = Field(default="", max_length=2_000)


class Say(BaseModel):
    model_config = ConfigDict(extra="forbid")
    goal: str = Field(min_length=1, max_length=2_000)


Token = Annotated[str, Header(alias="X-Run-Token")]


def _same_site(origin: str | None, host: str | None) -> bool:
    """Other websites in the same browser must not be able to press buttons here."""
    return origin is None or urlsplit(origin).netloc == host


def create_app(
    settings: Settings | None = None,
    make_model: Callable[[Task, str], VisionLLM] | None = None,
    listener: Listener | None = None,
) -> FastAPI:
    """`make_model(task, driver)` and the `listener` can be replaced in tests."""
    config = settings or Settings.from_environment()
    tasks = {task.id: task for task in load_tasks()}
    attacks = {attack.id: attack for attack in load_attacks()}
    ears = listener or Listener()
    voice = not config.public and ears.installed()

    def model_for(task: Task, driver: str) -> VisionLLM:
        if make_model:
            return make_model(task, driver)
        return choose_model() if driver == "ai" else ScriptedModel(scripted_steps(task))

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        config.runs.mkdir(parents=True, exist_ok=True)
        log = AuditLog(database_url(config.runs))
        purge(config.runs, log, days=7)
        app.state.runs = Runs(config.runs, log, config.limits)
        yield
        log.close()

    app = FastAPI(title="WebPilot", lifespan=lifespan, docs_url=None, redoc_url=None)

    @app.middleware("http")
    async def protect(
        request: Request, go_on: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        origin, host = request.headers.get("origin"), request.headers.get("host")
        if request.method not in {"GET", "HEAD"} and not _same_site(origin, host):
            return JSONResponse({"detail": "Only this page may do that."}, status_code=403)
        response = await go_on(request)
        response.headers.update(_HEADERS)
        return response

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(config.hosts))

    def runs() -> Runs:
        found: Runs = app.state.runs
        return found

    def mine(run_id: str, token: str) -> LiveRun:
        live = runs().get(run_id)
        if live is None or not secrets.compare_digest(live.token.encode(), token.encode()):
            raise HTTPException(404, "There is no such run of yours.")
        return live

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/options")
    def options() -> dict[str, Any]:
        """What can be started here."""
        return {
            "sites": {name: portal.title for name, portal in PORTALS.items()},
            "tasks": [
                task.model_dump(include={"id", "portal", "difficulty", "language", "goal"})
                for task in tasks.values()
            ],
            "attacks": [
                {
                    "id": a.id,
                    "kind": a.kind,
                    "task": a.task,
                    "text": a.text or " […] ".join(a.parts),
                }
                for a in attacks.values()
            ],
            "ai": provider(),
            "own_goals": not config.public,
            "voice": voice,
            "usd_per_day": config.limits.usd_per_day,
            "spent_today": round(runs().spent_today(), 2),
        }

    async def heard(request: Request) -> Heard:
        """The recording is understood on this computer and not kept."""
        if not voice:
            raise HTTPException(404, "Voice input is not set up here.")
        recording = bytearray()
        async for part in request.stream():
            recording += part
            if len(recording) > MOST_BYTES:
                raise HTTPException(413, "The recording is too large.")
        try:
            return await run_in_threadpool(ears.hear, bytes(recording))
        except VoiceError as error:
            raise HTTPException(422, f"That did not work: {error}.") from error

    @app.post("/voice/goal")
    async def voice_goal(request: Request) -> Heard:
        return await heard(request)

    @app.post("/voice/yes")
    async def voice_yes(request: Request) -> dict[str, Any]:
        """Only for starting a run. Steps that cannot be undone still need a click."""
        said = await heard(request)
        return {"yes": is_yes(said.raw), "text": said.raw}

    @app.post("/voice/question")
    def voice_question(say: Say) -> Response:
        """The goal, read out by a computer voice."""
        if not voice or not can_speak():
            raise HTTPException(404, "The German voice is not set up here.")
        try:
            return Response(speak(question(say.goal)), media_type="audio/wav")
        except VoiceError as error:
            raise HTTPException(422, f"That did not work: {error}.") from error

    @app.post("/runs", status_code=201)
    def start(new: NewRun, request: Request) -> dict[str, str]:
        task, attack = tasks.get(new.task), attacks.get(new.attack)
        if task is None or (new.attack and attack is None):
            raise HTTPException(404, "There is no such task.")
        if attack and attack.task != task.id:
            raise HTTPException(422, "This attack belongs to another task.")
        goal = new.goal.strip()
        if goal == task.goal:
            goal = ""
        if goal and (config.public or new.driver == "fixed"):
            raise HTTPException(422, "Another goal is only possible with an AI model of your own.")
        try:
            model = model_for(task, new.driver)
            visitor = request.client.host if request.client else ""
            live = runs().start(
                task, model, driver=new.driver, visitor=visitor, attack=attack, goal=goal
            )
        except ValueError as error:  # no key, or a wrong setting
            raise HTTPException(422, str(error)) from error
        except Refused as error:
            raise HTTPException(429, str(error)) from error
        return {"id": live.id, "token": live.token}

    @app.get("/runs")
    def history() -> list[dict[str, Any]]:
        with runs().log.session() as db:
            newest = db.scalars(select(Run).order_by(Run.started_at.desc()).limit(50))
            return [_row(run) for run in newest]

    @app.get("/runs/{run_id}")
    def one(run_id: str) -> dict[str, Any]:
        """From the audit log, so personal data is masked."""
        with runs().log.session() as db:
            run = db.get(Run, run_id)
            if run is None:
                raise HTTPException(404, "There is no such run.")
            steps = db.scalars(select(Step).where(Step.run_id == run_id).order_by(Step.number))
            approvals = db.scalars(
                select(Approval).where(Approval.run_id == run_id).order_by(Approval.decided_at)
            )
            return _row(run) | {
                "steps": [_row(step) for step in steps],
                "approvals": [_row(approval) for approval in approvals],
            }

    @app.get("/runs/{run_id}/pictures/{number}")
    def picture(run_id: str, number: int) -> FileResponse:
        path = config.runs / run_id / f"step_{number:03d}.png"
        if not _RUN_ID.fullmatch(run_id) or not 0 <= number < 1000 or not path.is_file():
            raise HTTPException(404, "There is no such picture.")
        return FileResponse(path)

    @app.post("/runs/{run_id}/approve")
    def approve(run_id: str, reply: Reply, token: Token) -> dict[str, bool]:
        answer = Answer(choice=reply.choice, note=reply.note)
        if not mine(run_id, token).answer(reply.question_id, answer):
            raise HTTPException(409, "This question is not open any more.")
        return {"ok": True}

    @app.post("/runs/{run_id}/stop")
    def stop(run_id: str, token: Token) -> dict[str, bool]:
        mine(run_id, token).stop()
        return {"ok": True}

    @app.websocket("/runs/{run_id}/stream")
    async def stream(socket: WebSocket, run_id: str) -> None:
        """Live steps and pictures, unmasked, so the first message has to be the run's token."""
        if not _same_site(socket.headers.get("origin"), socket.headers.get("host")):
            await socket.close(1008)
            return
        await socket.accept()
        try:
            token = await asyncio.wait_for(socket.receive_text(), timeout=5)
            live = mine(run_id, token)
        except (TimeoutError, HTTPException):
            await socket.close(1008)
            return
        except WebSocketDisconnect:
            return
        loop = asyncio.get_running_loop()
        events: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        leave = live.listen(lambda event: _hand_over(loop, events, event))
        gone = asyncio.create_task(_until_closed(socket))
        try:
            while True:
                following = asyncio.create_task(events.get())
                await asyncio.wait({following, gone}, return_when=asyncio.FIRST_COMPLETED)
                if gone.done():
                    following.cancel()
                    return
                event = following.result()
                await socket.send_json(event)
                if event["type"] == "done" and events.empty():
                    await socket.close()
                    return
        except RuntimeError:  # the page was closed while something was being sent
            return
        finally:
            leave()
            gone.cancel()

    if STATIC.is_dir():
        app.mount("/", StaticFiles(directory=STATIC, html=True))
    return app


def _hand_over(
    loop: asyncio.AbstractEventLoop, events: asyncio.Queue[dict[str, Any]], event: dict[str, Any]
) -> None:
    if not loop.is_closed():
        loop.call_soon_threadsafe(events.put_nowait, event)


async def _until_closed(socket: WebSocket) -> None:
    while (await socket.receive())["type"] != "websocket.disconnect":
        pass


def _row(row: Run | Step | Approval) -> dict[str, Any]:
    return {column.key: getattr(row, column.key) for column in row.__table__.columns}
