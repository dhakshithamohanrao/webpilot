"""Alembic entry point. `AuditLog` passes in its open connection."""

from __future__ import annotations

from pathlib import Path

from alembic import context

from webpilot.storage.audit import Base, _engine, database_url


def _run(connection: object) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata)  # type: ignore[arg-type]
    with context.begin_transaction():
        context.run_migrations()


given = context.config.attributes.get("connection")
if given is not None:
    _run(given)
else:  # called as `alembic` on the command line
    with _engine(database_url(Path("runs"))).begin() as opened:
        _run(opened)
