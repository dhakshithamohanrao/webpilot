"""Who did what, when, and who allowed it: one row per run, step and approval.

Works with Postgres (`WEBPILOT_DATABASE_URL`) and falls back to an SQLite file in `runs/`.
All text is masked before it gets here (see `webpilot.runs`).
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config
from sqlalchemy import JSON, DateTime, Engine, ForeignKey, create_engine, delete, event, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

DATABASE_VARIABLE = "WEBPILOT_DATABASE_URL"
_MIGRATIONS = Path(__file__).parent / "migrations"


class Base(DeclarativeBase):
    type_annotation_map = {datetime: DateTime(timezone=True), dict[str, Any]: JSON}  # noqa: RUF012


class Run(Base):
    __tablename__ = "runs"
    id: Mapped[str] = mapped_column(primary_key=True)
    started_at: Mapped[datetime]
    finished_at: Mapped[datetime | None]
    url: Mapped[str]
    goal: Mapped[str]
    model: Mapped[str]
    prompt_hash: Mapped[str]
    status: Mapped[str]
    message: Mapped[str]
    cost_usd: Mapped[float]


class Approval(Base):
    __tablename__ = "approvals"
    id: Mapped[str] = mapped_column(primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    step: Mapped[int]
    requested_at: Mapped[datetime]
    decided_at: Mapped[datetime]
    choice: Mapped[str]
    approver: Mapped[str]
    note: Mapped[str]
    target: Mapped[str]
    rule: Mapped[str]
    payload_hash: Mapped[str]
    fields: Mapped[dict[str, Any]]


class Step(Base):
    __tablename__ = "steps"
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True)
    number: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime]
    url: Mapped[str]
    screenshot: Mapped[str]
    input_hash: Mapped[str]
    reasoning: Mapped[str]
    action: Mapped[dict[str, Any]]
    target: Mapped[str]
    policy_label: Mapped[str]
    policy_rule: Mapped[str]
    approval_id: Mapped[str | None] = mapped_column(ForeignKey("approvals.id"))
    approver: Mapped[str | None]
    outcome: Mapped[str]
    detail: Mapped[str]
    cost_usd: Mapped[float]


def database_url(runs: Path) -> str:
    return os.environ.get(DATABASE_VARIABLE) or f"sqlite:///{(runs / 'audit.sqlite').as_posix()}"


def _engine(url: str) -> Engine:
    # Plain Postgres addresses are accepted; the installed driver is psycopg 3.
    if url.startswith(("postgres://", "postgresql://")):
        url = "postgresql+psycopg://" + url.split("://", 1)[1]
    engine = create_engine(url)
    if engine.dialect.name == "sqlite":
        event.listen(engine, "connect", lambda db, _: db.execute("PRAGMA foreign_keys=ON"))
    return engine


class AuditLog:
    def __init__(self, url: str) -> None:
        self.engine = _engine(url)
        config = Config()
        config.set_main_option("script_location", str(_MIGRATIONS).replace("%", "%%"))
        with self.engine.begin() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "head")

    @contextmanager
    def session(self) -> Iterator[Session]:
        with Session(self.engine) as session, session.begin():
            yield session

    def add(self, row: Base) -> None:
        with self.session() as session:
            session.add(row)

    def finish(self, run_id: str, status: str, message: str, cost_usd: float) -> None:
        with self.session() as session:
            run = session.get_one(Run, run_id)
            run.finished_at = datetime.now(UTC)
            run.status, run.message, run.cost_usd = status, message, cost_usd

    def purge(self, older_than: timedelta) -> list[str]:
        """Delete old runs with their steps and approvals; return their ids."""
        limit = datetime.now(UTC) - older_than
        with self.session() as session:
            ids = list(session.scalars(select(Run.id).where(Run.started_at < limit)))
            session.execute(delete(Step).where(Step.run_id.in_(ids)))
            session.execute(delete(Approval).where(Approval.run_id.in_(ids)))
            session.execute(delete(Run).where(Run.id.in_(ids)))
        return ids

    def close(self) -> None:
        self.engine.dispose()
