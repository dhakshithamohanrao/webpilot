"""Puts a team together for one run."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import NamedTuple

from webpilot.models.base import ModelError, Usage, VisionLLM
from webpilot.models.router import Router
from webpilot.models.structured import StructuredModel
from webpilot.team.agents import Advisor
from webpilot.team.documents import Document, LineReader, Reader, read_document


class Crew(NamedTuple):
    """Who helps the form filler. `None` means nobody does that job."""

    planner: Advisor | None = None
    reviewer: Advisor | None = None
    reader: Reader = LineReader()


def crew_of(model: VisionLLM, *, team: bool = True) -> Crew:
    """One AI model in all roles, each with its own instructions and only what it needs to know."""
    if isinstance(model, Router):
        model = model.large
    if not isinstance(model, StructuredModel):
        raise ValueError(f"{model.name} cannot plan, review or read documents")
    return Crew(model, model, model) if team else Crew(reader=model)


def read_all(paths: Sequence[Path], reader: Reader) -> tuple[list[Document], Usage]:
    documents, usage = [], Usage()
    for path in paths:
        try:
            document, cost = read_document(path, reader)
        except ModelError as error:
            raise ModelError(f"{path.name}: {error}", usage + error.usage) from error
        documents.append(document)
        usage += cost
    return documents, usage


def values_of(documents: Sequence[Document]) -> list[str]:
    """What has to be masked in everything that is saved."""
    return [fact.value for document in documents for fact in document.facts if len(fact.value) > 3]


def warning_of(documents: Sequence[Document]) -> str:
    return next((f"{d.name}: {d.warning}" for d in documents if d.warning), "")
