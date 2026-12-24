"""Traces and numbers about runs, for tools such as Grafana and Langfuse.

Only counts, durations, names of models and kinds of actions are sent, never what a page showed or
what the model was asked. Nothing is sent at all unless a program sets up an exporter.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import Any, get_args

from opentelemetry import metrics, trace
from opentelemetry.trace import Span, Status, StatusCode, set_span_in_context, use_span

from webpilot.agent import state
from webpilot.memory.experience import Experience
from webpilot.models.base import Proposal, Usage, Verdict, VisionLLM
from webpilot.perception.page_state import PageState

_tracer = trace.get_tracer("webpilot")
_meter = metrics.get_meter("webpilot")
_runs = _meter.create_counter("webpilot.runs", description="Finished runs by status")
_cost = _meter.create_counter("webpilot.cost", unit="USD", description="Cost of the AI model")
_steps = _meter.create_histogram(
    "webpilot.step.duration",
    unit="s",
    description="Time per step",
    explicit_bucket_boundaries_advisory=[0.25, 0.5, 1, 2, 4, 8, 15, 30, 60, 120],
)


class RunTelemetry:
    """One span for the run, below it one per step, below that one per question to the model."""

    def __init__(self, model: str) -> None:
        self._labels = {"model": model}
        self._run = _tracer.start_span("run", attributes={"webpilot.model": model})
        # Prometheus sees a counter grow only if it has seen it at zero before.
        for status in get_args(state.Status):
            _runs.add(0, self._labels | {"status": status})
        _cost.add(0, self._labels)
        self._step: Span | None = None

    def current_step(self) -> AbstractContextManager[Span]:
        """Whatever is traced in this block belongs to the current step."""
        return use_span(
            self._step or self._run, record_exception=False, set_status_on_exception=False
        )

    def begin_step(self, number: int) -> None:
        self._step = _tracer.start_span(
            "step",
            context=set_span_in_context(self._run),
            attributes={"webpilot.step": number},
        )

    def end_step(self, record: state.StepRecord | None = None) -> None:
        if self._step is None:
            return
        if record:
            self._step.set_attributes(
                {
                    "webpilot.action": record.action.kind,
                    "webpilot.outcome": record.check.outcome,
                    "webpilot.checked_by": record.check.by,
                    "webpilot.policy": record.decision.label if record.decision else "read",
                    "webpilot.warned": bool(record.warning),
                }
            )
            _steps.record(record.seconds, self._labels | {"action": record.action.kind})
        else:
            self._step.set_status(Status(StatusCode.ERROR))
        self._step.end()
        self._step = None

    def end(self, status: str, cost_usd: float) -> None:
        self.end_step()
        self._run.set_attributes({"webpilot.status": status, "webpilot.cost_usd": cost_usd})
        self._run.end()
        _runs.add(1, self._labels | {"status": status})
        _cost.add(cost_usd, self._labels)


class TracedModel:
    def __init__(self, model: VisionLLM) -> None:
        self.name = model.name
        self._model = model

    def _traced[T](self, what: str, ask: Callable[[], tuple[T, Usage]]) -> tuple[T, Usage]:
        attributes: dict[str, Any] = {
            "gen_ai.operation.name": "chat",
            "gen_ai.request.model": self.name,
            "webpilot.question": what,
        }
        # The text of an error could quote the page, so it is not recorded.
        with _tracer.start_as_current_span(
            f"chat {self.name}", attributes=attributes, record_exception=False,
            set_status_on_exception=False,
        ) as span:  # fmt: skip
            try:
                answer, usage = ask()
            except Exception:
                span.set_status(Status(StatusCode.ERROR))
                raise
            span.set_attributes(
                {
                    "gen_ai.usage.input_tokens": usage.input_tokens,
                    "gen_ai.usage.output_tokens": usage.output_tokens,
                    "webpilot.cost_usd": usage.cost_usd,
                }
            )
            return answer, usage

    def propose_action(
        self,
        goal: str,
        page_state: PageState,
        image: bytes,
        history: list[str],
        *,
        timeout_s: float,
        experience: Experience | None = None,
    ) -> tuple[Proposal, Usage]:
        return self._traced(
            "next action",
            lambda: self._model.propose_action(
                goal, page_state, image, history, timeout_s=timeout_s, experience=experience
            ),
        )

    def check(
        self, expectation: str, page_state: PageState, image: bytes, *, timeout_s: float
    ) -> tuple[Verdict, Usage]:
        return self._traced(
            "check",
            lambda: self._model.check(expectation, page_state, image, timeout_s=timeout_s),
        )
