"""Sends traces and numbers to an OpenTelemetry address, if one is set."""

from __future__ import annotations

import os

from opentelemetry import metrics, trace
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor


def set_up() -> bool:
    """Uses the standard variables, such as OTEL_EXPORTER_OTLP_ENDPOINT. See docs/monitoring.md."""
    everything = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
    only_traces = os.environ.get("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")
    resource = Resource.create({"service.name": "webpilot"})
    if everything or only_traces:
        traces = TracerProvider(resource=resource)
        traces.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
        trace.set_tracer_provider(traces)
    if everything:
        reader = PeriodicExportingMetricReader(OTLPMetricExporter(), export_interval_millis=15_000)
        metrics.set_meter_provider(MeterProvider(resource=resource, metric_readers=[reader]))
    return bool(everything or only_traces)
