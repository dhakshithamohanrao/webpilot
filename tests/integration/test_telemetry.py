from __future__ import annotations

import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from tests.conftest import Open
from webpilot import telemetry
from webpilot.actions.schema import Finish, Type
from webpilot.agent.graph import run_agent
from webpilot.models.base import Usage
from webpilot.models.scripted import ScriptedModel, find


@pytest.fixture
def spans(monkeypatch: pytest.MonkeyPatch) -> InMemorySpanExporter:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(telemetry, "_tracer", provider.get_tracer("test"))
    return exporter


def test_every_step_is_traced_without_its_content(
    open_page: Open, spans: InMemorySpanExporter
) -> None:
    session = open_page("text_input.html")
    label = session.observe()[0].elements[0].name
    model = ScriptedModel(
        [
            lambda page: Type(element_id=find(page, label), text="Geheim", reason="Geheim"),
            lambda _: Finish(summary="Geheim", success=True, reason="Geheim"),
        ],
        usage=Usage(input_tokens=7, cost_usd=0.01),
    )
    state = run_agent("Geheim", session, model, gate=None)
    assert state.status == "success"
    found = spans.get_finished_spans()
    (run,) = [span for span in found if span.name == "run"]
    steps = [span for span in found if span.name == "step"]
    questions = [span for span in found if span.name == "chat scripted"]
    assert [s.attributes["webpilot.action"] for s in steps if s.attributes] == ["type", "finish"]
    assert all(s.parent and s.parent.span_id == run.context.span_id for s in steps)
    parents = [q.parent.span_id for q in questions if q.parent]
    # The second step has two questions: what to do, and whether the goal is reached.
    assert parents == [steps[0].context.span_id, *[steps[1].context.span_id] * 2]
    assert run.attributes
    assert run.attributes["webpilot.status"] == "success"
    assert "Geheim" not in "".join(span.to_json() for span in found)
