"""AUD-028: Prometheus export, OpenTelemetry tracing and PHI-free exception logs.

Database-free: a minimal FastAPI app carries the production middleware.
"""

from __future__ import annotations

import json
import logging
import sys

from fastapi import FastAPI
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app.core.config import get_settings
from app.core.logging import StructuredFormatter
from app.core.middleware import correlation_id_middleware
from app.core.observability import (
    DURATION_BUCKETS_MS,
    HttpRequestMetrics,
    OperationalMetrics,
    http_metrics,
    observed,
)
from app.core.prometheus import PrometheusExposition
from app.core.tracing import FASTAPI_NATIVE_TELEMETRY_OFF, TracingConfigurator

SECRET = "Patient Asha Verma is HIV positive"


def _exporter() -> InMemorySpanExporter:
    exporter = InMemorySpanExporter()
    processor = SimpleSpanProcessor(exporter)
    provider = TracingConfigurator.configure(get_settings(), processor=processor)
    assert provider is not None
    if processor not in provider._active_span_processor._span_processors:  # noqa: SLF001
        provider.add_span_processor(processor)  # already configured by another test
    return exporter


@observed("retrieval.hybrid")
def _failing_retrieval() -> None:
    raise ValueError(SECRET)


def _app() -> FastAPI:
    application = FastAPI(telemetry=FASTAPI_NATIVE_TELEMETRY_OFF)  # as in production
    application.middleware("http")(correlation_id_middleware)

    @application.get("/items/{item_id}")
    def item(item_id: str) -> dict[str, str]:
        return {"id": item_id}

    @application.get("/broken")
    def broken() -> None:
        _failing_retrieval()

    return application


def test_the_exposition_has_cumulative_histograms() -> None:
    operations, http = OperationalMetrics(), HttpRequestMetrics()
    for duration in (3, 40, 40, 900, 120_000):  # the last exceeds every bound
        operations.record("retrieval.hybrid", "success", "none", duration)
    http.record("GET", "/api/v1/patients/{patient_id}", 200, 30)
    http.record("BREW", "/x", 999, 30)

    text = PrometheusExposition(operations, http).render()

    labels = 'category="none",operation="retrieval.hybrid",outcome="success"'
    assert f"mediflow_operation_total{{{labels}}} 5" in text.replace(
        'operation="retrieval.hybrid",outcome="success",category="none"', labels
    )
    buckets = [
        line
        for line in text.splitlines()
        if line.startswith("mediflow_operation_duration_seconds_bucket")
    ]
    counts = [int(line.rsplit(" ", 1)[1]) for line in buckets]
    assert counts == sorted(counts), "buckets must be cumulative"
    assert counts[-1] == 5 and 'le="+Inf"' in buckets[-1]
    assert len(buckets) == len(DURATION_BUCKETS_MS) + 1
    assert 'route="/api/v1/patients/{patient_id}"' in text
    assert 'method="OTHER",route="/x",status="000"' in text


def test_requests_are_labelled_by_route_template_never_by_raw_path() -> None:
    before = http_metrics.snapshot().get(("GET", "/items/{item_id}", "200"))

    TestClient(_app()).get("/items/patient-1234")

    after = http_metrics.snapshot()[("GET", "/items/{item_id}", "200")]
    assert after.count == (before.count if before else 0) + 1
    assert not any("patient-1234" in key[1] for key in http_metrics.snapshot())


def test_requests_and_operations_become_spans_without_exception_text() -> None:
    exporter = _exporter()
    exporter.clear()
    client = TestClient(_app(), raise_server_exceptions=False)

    client.get("/items/42")
    client.get("/broken")

    spans: list[ReadableSpan] = list(exporter.get_finished_spans())
    names = [span.name for span in spans]
    assert "GET /items/{item_id}" in names
    server = next(span for span in spans if span.name == "GET /items/{item_id}")
    assert server.attributes is not None
    assert server.attributes["http.route"] == "/items/{item_id}"
    assert server.attributes["http.response.status_code"] == 200

    operation = next(span for span in spans if span.name == "retrieval.hybrid")
    assert operation.status.status_code.name == "ERROR"
    assert operation.attributes is not None
    assert operation.attributes["mediflow.error_category"] in {"retrieval", "validation"}
    server_spans = [span for span in spans if span.name == "GET /broken"]
    assert len(server_spans) == 1, "exactly one server span per request"
    assert operation.parent is not None
    assert operation.parent.span_id == server_spans[0].context.span_id
    serialized = json.dumps([span.to_json() for span in spans])
    assert SECRET not in serialized
    assert "42" not in json.dumps([span.name for span in spans])


def test_an_incoming_traceparent_continues_the_callers_trace() -> None:
    exporter = _exporter()
    exporter.clear()
    trace_id = "4bf92f3577b34da6a3ce929d0e0e4736"
    parent_id = "00f067aa0ba902b7"

    TestClient(_app()).get("/items/1", headers={"traceparent": f"00-{trace_id}-{parent_id}-01"})

    server = next(s for s in exporter.get_finished_spans() if s.name == "GET /items/{item_id}")
    assert f"{server.context.trace_id:032x}" == trace_id
    assert server.parent is not None and f"{server.parent.span_id:016x}" == parent_id


def test_exception_logs_carry_type_and_code_locations_but_never_the_message() -> None:
    try:
        _failing_retrieval()
    except ValueError:
        record = logging.LogRecord(
            "mediflow.test", logging.ERROR, __file__, 1, SECRET, None, sys.exc_info()
        )

    output = StructuredFormatter().format(record)

    payload = json.loads(output)
    assert payload["exception_type"] == "ValueError"
    assert "test_observability_export.py:_failing_retrieval:" in payload["stack"]
    assert SECRET not in output
