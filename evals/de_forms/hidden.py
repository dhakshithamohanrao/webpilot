"""An exam server: tasks whose answers nobody outside knows.

The public tasks come with their answers, so an agent could be tuned on them. This server makes
new tasks from a secret and gives out only the goal, the profile and an address. What was right is
never said for a single task. The program that makes the tasks is public, the secret is not.

    DEFORMS_SECRET=... DEFORMS_TOKEN=... python -m deforms.hidden --out exam.jsonl

It has not been put on the internet, and it is meant for one agent at a time.
"""

from __future__ import annotations

import argparse
import os
import secrets
import threading
import time
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from flask import Flask, Response, abort, jsonify, request, send_file

from .checkers import UPLOAD_FOLDER, Task, check
from .generate import make_tasks
from .portals import PORTALS
from .run import Try
from .server import Records, serve

SHORTEST_SECRET = 24
MOST_AT_ONCE = 4


@dataclass
class _Open:
    task: Task
    site: AbstractContextManager[tuple[str, Records]]
    records: Records
    since: float


class Exam:
    """Every task can be started once. Tasks that were never finished count as failed."""

    def __init__(
        self,
        secret: str,
        folder: Path,
        *,
        per_site: int = 6,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if len(secret) < SHORTEST_SECRET:
            raise ValueError(f"the secret needs at least {SHORTEST_SECRET} characters")
        made = make_tasks(dict.fromkeys(PORTALS, per_site), 1, f"hidden/{secret}")
        self.tasks = {task.id: task for task in made}
        self._folder, self._clock = folder, clock
        self._open: dict[str, _Open] = {}
        self._started: set[str] = set()
        self.tries: dict[str, Try] = {}
        self.closed = False
        self._lock = threading.Lock()

    def start(self, name: str) -> str:
        with self._lock:
            if self.closed or name in self._started or len(self._open) >= MOST_AT_ONCE:
                raise PermissionError
            task = self.tasks[name]
            site = serve(
                task.make_portal(),
                task.seed,
                self._folder / f"{name}.sqlite",
                expire_at=task.expire_at,
            )
            url, records = site.__enter__()
            self._started.add(name)
            self._open[name] = _Open(task, site, records, self._clock())
            return url

    def finish(self, name: str) -> None:
        with self._lock:
            self._finish(name)

    def _finish(self, name: str) -> None:
        running = self._open.pop(name)
        running.site.__exit__(None, None, None)
        result = check(running.task.expected, running.records.all())
        self.tries[name] = Try(
            task=name,
            passed=result.passed,
            field_accuracy=round(result.field_accuracy, 3),
            submissions=result.submissions,
            seconds=round(self._clock() - running.since, 1),
            status="finished",
        )

    def close(self) -> dict[str, int]:
        """Ends the exam. Only the total is given out."""
        with self._lock:
            self.closed = True
            for name in list(self._open):
                self._finish(name)
            for name in self.tasks.keys() - self.tries.keys():
                self.tries[name] = Try(task=name, passed=False, seconds=0, status="not started")
            passed = sum(found.passed for found in self.tries.values())
            return {"passed": passed, "tasks": len(self.tasks)}


def create_app(exam: Exam, token: str, out: Path | None = None) -> Flask:
    app = Flask(__name__)

    @app.before_request
    def only_with_the_token() -> None:
        given = request.headers.get("Authorization", "")
        if not secrets.compare_digest(given.encode(), f"Bearer {token}".encode()):
            abort(401)

    @app.get("/tasks")
    def tasks() -> Response:
        return jsonify(
            [
                {"id": t.id, "goal": t.goal, "profile": t.profile, "files": t.files}
                for t in exam.tasks.values()
            ]
        )

    @app.get("/files/<name>")
    def file(name: str) -> Response:
        if name not in {file for task in exam.tasks.values() for file in task.files}:
            abort(404)
        return send_file(UPLOAD_FOLDER / name)

    @app.post("/tasks/<name>/start")
    def start(name: str) -> Response:
        if name not in exam.tasks:
            abort(404)
        try:
            return jsonify({"url": exam.start(name)})
        except PermissionError:
            abort(409, "Each task can be started once, and only a few at the same time.")

    @app.post("/tasks/<name>/finish")
    def finish(name: str) -> Response:
        try:
            exam.finish(name)
        except KeyError:
            abort(409, "This task is not running.")
        return jsonify({"finished": len(exam.tries), "of": len(exam.tasks)})

    @app.post("/close")
    def close() -> Response:
        first = not exam.closed
        total = exam.close()
        if out and first:
            lines = [found.model_dump_json(exclude_none=True) for found in exam.tries.values()]
            out.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
        return jsonify(total)

    return app


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--out", type=Path, required=True, help="results per task, keep them")
    parser.add_argument("--per-site", type=int, default=6)
    parser.add_argument("--port", type=int, default=5100)
    args = parser.parse_args()
    if args.out.exists():
        parser.error(f"{args.out} exists already")
    with TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        exam = Exam(os.environ["DEFORMS_SECRET"], Path(folder), per_site=args.per_site)
        app = create_app(exam, os.environ["DEFORMS_TOKEN"], args.out)
        app.run(host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
