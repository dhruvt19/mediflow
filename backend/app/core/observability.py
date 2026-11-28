"""Privacy-safe operation telemetry.

Counters and duration histograms are process-local and reset at restart.
``/api/v1/metrics`` (JSON) and ``/api/v1/metrics/prometheus`` (text format,
AUD-028) expose them to authorized readers only; each process is scraped as
its own target. Only closed operation/outcome/category vocabularies, route
templates, methods and status codes are labels. Each instrumented operation is
also an OpenTelemetry span (a no-op unless tracing is configured) carrying the
same closed vocabulary - never arguments, results or exception messages.
Durable workflow identity continues to belong to LangGraph state.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import wraps
from inspect import signature
from threading import Lock
from typing import Any, ParamSpec, TypeVar

from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode

P = ParamSpec("P")
R = TypeVar("R")

# Explicit extension marker shared by the setter and duplicate-log check.
_TELEMETRY_MARKER = "_telemetry_logged"

OPERATIONS = frozenset(
    {
        "api.request",
        "workflow.prepare",
        "workflow.start",
        "workflow.resume",
        "workflow.regenerate",
        "checkpoint.read",
        "checkpoint.write",
        "node.intake",
        "node.records",
        "node.knowledge",
        "node.documentation",
        "node.action",
        "human.review",
        "retrieval.records",
        "retrieval.hybrid",
        "retrieval.qdrant",
        "retrieval.elasticsearch",
        "retrieval.rerank",
        "llm.complete",
        "llm.provider",
        "grounding.validate",
        "action.execute",
        "action.request",
        "database.transaction",
    }
)
CATEGORIES = frozenset(
    {
        "none",
        "validation",
        "authorization",
        "not_found",
        "state_conflict",
        "idempotency_conflict",
        "dependency_timeout",
        "dependency_unavailable",
        "provider",
        "retrieval",
        "structured_output",
        "database",
        "internal",
    }
)
OUTCOMES = frozenset({"success", "failure", "approve", "reject", "failed", "rejected"})
trace_context: ContextVar[dict[str, str | None]] = ContextVar("telemetry_trace", default={})


def _exception_chain(exc: BaseException) -> Iterator[BaseException]:
    """Visit each cause once, including chains with cycles."""
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        yield current
        current = current.__cause__


def _direct_error_category(exc: BaseException) -> str | None:
    """Recognize a category on this exception without following its cause."""
    code = getattr(exc, "error_code", "")
    name = type(exc).__name__.lower()
    category: str | None = None
    if "timeout" in name or isinstance(exc, TimeoutError):
        category = "dependency_timeout"
    elif "idempotency" in code:
        category = "idempotency_conflict"
    elif "schema" in code:
        category = "structured_output"
    elif "llm" in code:
        category = "provider"
    elif "backend_unavailable" in code:
        category = "dependency_unavailable"
    elif "knowledge" in code:
        category = "retrieval"
    else:
        status = getattr(exc, "status_code", None)
        if status in (401, 403):
            category = "authorization"
        elif status == 404:
            category = "not_found"
        elif status == 409:
            category = "state_conflict"
        elif status in (400, 422) or "validationerror" in name:
            category = "validation"
        elif type(exc).__module__.startswith(("sqlalchemy", "psycopg")) or code in {
            "database_constraint_violation",
            "transaction_retryable",
        }:
            category = "database"
    return category


def error_category(exc: BaseException) -> str:
    """Classify without inspecting exception messages or request payloads.

    A backend-unavailable wrapper inherits only a timeout from its cause.
    Other recognized categories stop traversal, preserving their precedence.
    """
    backend_unavailable = False
    for cause in _exception_chain(exc):
        category = _direct_error_category(cause)
        if category == "dependency_unavailable":
            backend_unavailable = True
        elif category is not None:
            if backend_unavailable and category != "dependency_timeout":
                return "dependency_unavailable"
            return category
    return "dependency_unavailable" if backend_unavailable else "internal"


#: Histogram bucket upper bounds in milliseconds (Prometheus ``le`` in seconds).
DURATION_BUCKETS_MS: tuple[float, ...] = (
    5,
    10,
    25,
    50,
    100,
    250,
    500,
    1000,
    2000,
    5000,
    10000,
    30000,
    60000,
)


def _bucket_index(duration_ms: float) -> int | None:
    """Index of the first bucket holding ``duration_ms``; None above the last bound."""
    for index, bound in enumerate(DURATION_BUCKETS_MS):
        if duration_ms <= bound:
            return index
    return None


@dataclass(frozen=True)
class Measurement:
    count: int = 0
    duration_ms_total: float = 0.0


class OperationalMetrics:
    """Thread-safe bounded counters, duration totals and duration histograms."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._values: dict[tuple[str, str, str], Measurement] = {}
        self._buckets: dict[tuple[str, str, str], list[int]] = {}

    def record(self, operation: str, outcome: str, category: str, duration_ms: float) -> None:
        if operation not in OPERATIONS or outcome not in OUTCOMES or category not in CATEGORIES:
            raise ValueError("Telemetry labels must use the closed vocabulary")
        key = (operation, outcome, category)
        elapsed = max(0.0, duration_ms)
        index = _bucket_index(elapsed)
        with self._lock:
            previous = self._values.get(key, Measurement())
            self._values[key] = Measurement(
                previous.count + 1, previous.duration_ms_total + elapsed
            )
            counts = self._buckets.setdefault(key, [0] * len(DURATION_BUCKETS_MS))
            if index is not None:
                counts[index] += 1

    def snapshot(self) -> dict[tuple[str, str, str], Measurement]:
        with self._lock:
            return dict(self._values)

    def histogram_snapshot(self) -> dict[tuple[str, str, str], tuple[int, ...]]:
        """Per-bucket (non-cumulative) counts for each series."""
        with self._lock:
            return {key: tuple(counts) for key, counts in self._buckets.items()}


@dataclass(frozen=True)
class RequestCount:
    count: int = 0


@dataclass(frozen=True)
class RequestDuration:
    count: int = 0
    duration_ms_total: float = 0.0
    buckets: tuple[int, ...] = (0,) * len(DURATION_BUCKETS_MS)


_HTTP_METHODS = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"})


class HttpRequestMetrics:
    """Request counts by (method, route template, status) and durations by route.

    The route is the matched *template* (``/api/v1/patients/{patient_id}``) or
    ``unmatched``; ids and query strings never become labels.
    """

    def __init__(self) -> None:
        self._lock = Lock()
        self._counts: dict[tuple[str, str, str], RequestCount] = {}
        self._durations: dict[tuple[str, str], RequestDuration] = {}

    def record(self, method: str, route: str, status_code: int, duration_ms: float) -> None:
        method = method if method in _HTTP_METHODS else "OTHER"
        status = str(status_code) if 100 <= status_code <= 599 else "000"
        elapsed = max(0.0, duration_ms)
        index = _bucket_index(elapsed)
        with self._lock:
            key = (method, route, status)
            self._counts[key] = RequestCount(self._counts.get(key, RequestCount()).count + 1)
            previous = self._durations.get((method, route), RequestDuration())
            buckets = list(previous.buckets)
            if index is not None:
                buckets[index] += 1
            self._durations[(method, route)] = RequestDuration(
                previous.count + 1, previous.duration_ms_total + elapsed, tuple(buckets)
            )

    def snapshot(self) -> dict[tuple[str, str, str], RequestCount]:
        with self._lock:
            return dict(self._counts)

    def duration_snapshot(self) -> dict[tuple[str, str], RequestDuration]:
        with self._lock:
            return dict(self._durations)


metrics = OperationalMetrics()
http_metrics = HttpRequestMetrics()
_tracer = trace.get_tracer("mediflow")


@contextmanager
def trace_scope(**identifiers: str | None) -> Iterator[None]:
    context = {**trace_context.get(), **identifiers}
    token = trace_context.set(context)
    try:
        yield
    finally:
        trace_context.reset(token)


def record_operation(
    operation: str,
    outcome: str,
    category: str,
    duration_ms: float,
    *,
    emit_log: bool = True,
    details: dict[str, str | int] | None = None,
) -> None:
    metrics.record(operation, outcome, category, duration_ms)
    if not emit_log:
        return
    logging.getLogger(__name__).log(
        logging.WARNING if category != "none" else logging.INFO,
        "Operation completed",
        extra={
            "event": "operation.completed",
            "operation": operation,
            "outcome": outcome,
            "error_category": category,
            "duration_ms": duration_ms,
            **trace_context.get(),
            **(details or {}),
        },
    )


def observed(operation: str) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Instrument a synchronous boundary without changing results or exceptions.

    State/context arguments supply durable trace identity even in a new process.
    Each operation owns one measurement; nested operations are distinct series.
    No exception text, arguments, results or stack traces enter telemetry.
    """
    if operation not in OPERATIONS:
        raise ValueError("Unknown telemetry operation")

    def decorate(function: Callable[P, R]) -> Callable[P, R]:
        parameters = signature(function)

        @wraps(function)
        def wrapped(*args: P.args, **kwargs: P.kwargs) -> R:
            identifiers = _trace_identifiers(parameters.bind(*args, **kwargs).arguments)
            with (
                trace_scope(**identifiers),
                _tracer.start_as_current_span(
                    operation, record_exception=False, set_status_on_exception=False
                ) as span,
            ):
                started = time.perf_counter()
                outcome, category = "success", "none"
                emit_log = operation != "llm.complete"
                try:
                    result = function(*args, **kwargs)
                    outcome, category = _result_outcome(result, identifiers)
                    return result
                except Exception as exc:
                    outcome = "failure"
                    category, emit_log = _failure_outcome(exc, operation, emit_log)
                    raise
                finally:
                    _close_span(span, outcome, category)
                    with trace_scope(**identifiers):
                        record_operation(
                            operation,
                            outcome,
                            category,
                            (time.perf_counter() - started) * 1000,
                            emit_log=emit_log,
                        )

        return wrapped

    return decorate


def _trace_identifiers(bound: Mapping[str, Any]) -> dict[str, str | None]:
    """Durable trace identity from a call's ``state``/``context``/``workflow_id`` argument."""
    state = bound.get("state") or bound.get("initial_state")
    context = bound.get("context")
    if isinstance(state, dict):
        return {key: state.get(key) for key in ("correlation_id", "workflow_id")}
    if context is not None:
        return {
            key: str(value) if value is not None else None
            for key in ("correlation_id", "workflow_id")
            if (value := getattr(context, key, None)) is not None
        }
    if bound.get("workflow_id") is not None:
        return {"workflow_id": str(bound["workflow_id"])}
    return {}


def _result_outcome(result: object, identifiers: dict[str, str | None]) -> tuple[str, str]:
    """Outcome and category of a call that returned (it may still report failure)."""
    persisted = getattr(result, "values", None)
    if not isinstance(persisted, dict):
        persisted = getattr(result, "input_metadata", None)
    if isinstance(persisted, dict) and "correlation_id" in persisted:
        identifiers["correlation_id"] = persisted["correlation_id"]
    outcome, category = "success", "none"
    status = getattr(result, "status", None)
    if getattr(status, "value", status) in ("failed", "rejected"):
        outcome = str(getattr(status, "value", status))
        if outcome == "failed":
            overlap = getattr(result, "error_code", None) == "appointment_overlap"
            category = "state_conflict" if overlap else "internal"
    if isinstance(result, dict) and result.get("current_stage") == "rejected":
        outcome = "rejected"
    if isinstance(result, dict) and result.get("error"):
        outcome, category = "failure", "validation"
    return outcome, category


def _failure_outcome(exc: Exception, operation: str, emit_log: bool) -> tuple[str, bool]:
    """Category of a raised error, and whether this layer logs it (only once per chain)."""
    category = error_category(exc)
    if category == "internal" and operation == "llm.complete":
        emit_log = True
    if category == "internal" and operation.startswith("retrieval."):
        category = "retrieval"
    if any(getattr(cause, _TELEMETRY_MARKER, False) for cause in _exception_chain(exc)):
        emit_log = False
    if emit_log:
        setattr(exc, _TELEMETRY_MARKER, True)
    return category, emit_log


def _close_span(span: trace.Span, outcome: str, category: str) -> None:
    span.set_attribute("mediflow.outcome", outcome)
    span.set_attribute("mediflow.error_category", category)
    if category != "none":
        span.set_status(Status(StatusCode.ERROR))
