"""Isolated telemetry contracts. Run with --noconftest; no schema lifecycle."""

from __future__ import annotations

import json
import logging
import uuid
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core import observability as telemetry
from app.core.exceptions import (
    IdempotencyKeyReusedError,
    KnowledgeBackendUnavailableError,
    LlmTimeoutError,
    register_exception_handlers,
)
from app.core.logging import StructuredFormatter
from app.core.middleware import correlation_id_middleware
from app.llm.client import OpenAICompatibleLlmClient
from app.llm.types import LlmRequest
from app.orchestration.nodes import build_documentation_node, human_review_node
from app.orchestration.runtime import GraphRuntime
from app.rag.models import RetrievalFilters
from app.rag.retrievers import LexicalRetriever


@pytest.fixture
def counters(monkeypatch):
    registry = telemetry.OperationalMetrics()
    monkeypatch.setattr(telemetry, "metrics", registry)
    return registry


def test_formatter_omits_nested_phi_messages_and_exception_chains():
    secret = "PATIENT-PHI-BEARER-SECRET"
    record = logging.LogRecord("app.test", logging.ERROR, __file__, 1, secret, (), None)
    record.exc_info = (RuntimeError, RuntimeError(secret), None)
    record.password = secret
    record.data = {"nested": {"authorization": secret, "prompt": secret}}
    record.event = "operation.completed"
    record.operation = "retrieval.records"
    record.duration_ms = 1.25
    record.error_category = "database"
    with telemetry.trace_scope(correlation_id="origin", workflow_id="workflow"):
        output = StructuredFormatter().format(record)
    assert secret not in output
    assert "Traceback" not in output
    parsed = json.loads(output)
    assert parsed["severity"] == "ERROR"
    assert parsed["correlation_id"] == "origin"
    assert parsed["workflow_id"] == "workflow"
    assert parsed["duration_ms"] == 1.25
    assert parsed["event"] == "operation.completed"
    assert parsed["timestamp"].endswith("+00:00")


def test_metrics_closed_labels_and_thread_safety():
    registry = telemetry.OperationalMetrics()
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda _: registry.record("api.request", "success", "none", 2), range(100)))
    assert registry.snapshot()[("api.request", "success", "none")] == telemetry.Measurement(
        100, 200
    )
    for labels in [
        ("patient-id", "success", "none"),
        ("api.request", "secret", "none"),
        ("api.request", "success", "raw-exception"),
    ]:
        with pytest.raises(ValueError):
            registry.record(*labels, 1)
    copy = registry.snapshot()
    copy.clear()
    assert registry.snapshot()


def test_nested_failures_measure_once_per_boundary_without_duplicate_error_logs(
    counters, monkeypatch, caplog
):
    ticks = iter([1.0, 1.1, 1.4, 1.6])
    monkeypatch.setattr(telemetry.time, "perf_counter", lambda: next(ticks))

    @telemetry.observed("retrieval.records")
    def dependency(state):
        raise TimeoutError("clinical secret")

    @telemetry.observed("node.records")
    def node(state):
        dependency(state)

    state = {"correlation_id": "persisted-origin", "workflow_id": "workflow"}
    with caplog.at_level(logging.INFO), telemetry.trace_scope(correlation_id="later-request"):
        with pytest.raises(TimeoutError, match="clinical secret"):
            node(state)
        assert telemetry.trace_context.get()["correlation_id"] == "later-request"
    logs = [r for r in caplog.records if getattr(r, "event", None) == "operation.completed"]
    assert len(logs) == 1
    assert logs[0].correlation_id == "persisted-origin"
    assert logs[0].error_category == "dependency_timeout"
    assert "clinical secret" not in caplog.text
    samples = counters.snapshot()
    assert samples[("retrieval.records", "failure", "dependency_timeout")].count == 1
    assert samples[("retrieval.records", "failure", "dependency_timeout")].duration_ms_total == (
        pytest.approx(300)
    )
    assert samples[("node.records", "failure", "dependency_timeout")].count == 1


@pytest.mark.parametrize("header", [None, "", "opaque-existing-trace"])
def test_api_headers_errors_and_request_context_cleanup(counters, header):
    app = FastAPI()
    app.middleware("http")(correlation_id_middleware)
    register_exception_handlers(app)

    @app.get("/ok")
    def ok():
        return {"correlation": telemetry.trace_context.get()["correlation_id"]}

    @app.get("/conflict")
    def conflict():
        raise IdempotencyKeyReusedError()

    with TestClient(app) as client:
        response = client.get("/ok", headers={"X-Correlation-ID": header} if header else {})
        correlation = response.headers["X-Correlation-ID"]
        assert response.json()["correlation"] == correlation
        if header:
            assert correlation == header
        else:
            assert str(uuid.UUID(correlation)) == correlation
        error = client.get("/conflict", headers={"X-Correlation-ID": "request-two"})
    assert error.status_code == 409
    assert error.json()["correlation_id"] == "request-two"
    assert error.json()["error_code"] == "idempotency_key_reused"
    assert counters.snapshot()[("api.request", "failure", "idempotency_conflict")].count == 1
    assert counters.snapshot()[("api.request", "success", "none")].count == 1
    assert telemetry.trace_context.get() == {}


def test_provider_timeout_and_retrieval_translation_keep_original_contracts(counters):
    def timeout(request):
        raise httpx.ReadTimeout("secret-provider-context")

    with httpx.Client(transport=httpx.MockTransport(timeout)) as http:
        client = OpenAICompatibleLlmClient(
            base_url="https://example.invalid",
            api_key="secret",
            model="m",
            timeout_seconds=2,
            http_client=http,
        )
        with pytest.raises(LlmTimeoutError):
            client.complete(LlmRequest("documentation", "v1", "secret", "clinical"))

    class Index:
        def search(self, *args, **kwargs):
            raise ConnectionError("sensitive-url")

    with pytest.raises(KnowledgeBackendUnavailableError):
        LexicalRetriever(Index()).retrieve(
            "private query", top_k=1, filters=RetrievalFilters(), generation_id="g"
        )
    assert counters.snapshot()[("llm.provider", "failure", "dependency_timeout")].count == 1
    assert (
        counters.snapshot()[("retrieval.elasticsearch", "failure", "dependency_unavailable")].count
        == 1
    )


def test_checkpoint_and_node_trace_survive_reconstructed_runtime(counters, caplog, monkeypatch):
    state = {
        "correlation_id": "durable-origin",
        "workflow_id": str(uuid.uuid4()),
        "encounter_id": str(uuid.uuid4()),
    }
    node = build_documentation_node(SimpleNamespace(generate=lambda state: {"mock": True}))

    class Graph:
        def invoke(self, command, config):
            return node(dict(state))

        def get_state(self, config):
            return SimpleNamespace(values=dict(state))

    # A fresh runtime/context obtains identity from persisted state, not memory.
    runtime = GraphRuntime(None, Graph())
    snapshot = runtime.get_state(workflow_id=uuid.UUID(state["workflow_id"]))
    with (
        caplog.at_level(logging.INFO),
        telemetry.trace_scope(
            request_correlation_id="resume-request",
            correlation_id=snapshot.values["correlation_id"],
        ),
    ):
        runtime.resume("approve", workflow_id=uuid.UUID(state["workflow_id"]))
        monkeypatch.setattr("app.orchestration.nodes.interrupt", lambda request: "approve")
        human_review_node(state)
    records = [r for r in caplog.records if getattr(r, "operation", None) == "node.documentation"]
    assert records[0].correlation_id == "durable-origin"
    assert records[0].request_correlation_id == "resume-request"
    assert counters.snapshot()[("human.review", "approve", "none")].count == 1


def test_telemetry_requires_no_exporter(counters):
    @telemetry.observed("checkpoint.write")
    def write():
        return "unchanged"

    assert write() == "unchanged"
    assert counters.snapshot()[("checkpoint.write", "success", "none")].count == 1


def test_structured_retries_count_one_logical_call_and_preserve_attempts(counters):
    from pydantic import BaseModel

    from app.llm.fake import FakeLlmClient
    from app.llm.structured import complete_structured

    class Output(BaseModel):
        value: int

    client = FakeLlmClient()
    client.queue("v1", "malformed", '{"value": 2}')
    output, result = complete_structured(
        client,
        LlmRequest("documentation", "v1", "secret", "clinical"),
        Output,
        max_attempts=3,
    )
    assert output.value == 2 and result.retry_count == 1
    assert len(client.calls) == 2
    assert counters.snapshot()[("llm.complete", "success", "none")].count == 1
    assert counters.snapshot()[("llm.complete", "success", "none")].duration_ms_total >= 0


def test_api_unexpected_failure_remains_safe_and_measured(counters, caplog):
    app = FastAPI()
    app.middleware("http")(correlation_id_middleware)
    register_exception_handlers(app)

    @app.get("/failure")
    @telemetry.observed("retrieval.records")
    def failure():
        raise RuntimeError("PATIENT-CONTENT-SECRET")

    with caplog.at_level(logging.INFO), TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/failure", headers={"X-Correlation-ID": "failure-request"})
    assert response.status_code == 500
    assert response.json()["error_code"] == "internal_server_error"
    assert response.json()["correlation_id"] == "failure-request"
    assert "PATIENT-CONTENT-SECRET" not in response.text + caplog.text
    assert not [
        r for r in caplog.records if getattr(r, "event", None) == "request.unexpected_error"
    ]
    assert counters.snapshot()[("api.request", "failure", "internal")].count == 1


def test_translated_retrieval_timeout_retains_timeout_category():
    try:
        try:
            raise TimeoutError("secret")
        except TimeoutError as exc:
            raise KnowledgeBackendUnavailableError() from exc
    except KnowledgeBackendUnavailableError as exc:
        assert telemetry.error_category(exc) == "dependency_timeout"


def test_api_log_uses_route_template_without_patient_path_or_query(counters, caplog):
    app = FastAPI()
    app.middleware("http")(correlation_id_middleware)

    @app.get("/patients/{patient_id}")
    def resource(patient_id: str):
        return {"ok": True}

    with caplog.at_level(logging.INFO), TestClient(app) as client:
        assert client.get("/patients/PRIVATE-ID?notes=SECRET").status_code == 200
    record = next(r for r in caplog.records if getattr(r, "operation", None) == "api.request")
    output = StructuredFormatter().format(record)
    assert "PRIVATE-ID" not in output and "SECRET" not in output
    assert record.route == "/patients/{patient_id}"
    assert record.method == "GET" and record.http_status == 200
    assert list(counters.snapshot()) == [("api.request", "success", "none")]
