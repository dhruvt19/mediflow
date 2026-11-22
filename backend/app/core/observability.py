"""Privacy-safe operation telemetry, using only the standard library.

Counters are process-local and reset at restart. `/api/v1/metrics` exposes
JSON snapshots; there is no cross-worker aggregation or Prometheus exporter.
Only closed operation/outcome/category vocabularies are stored as labels.
Durable workflow identity continues to belong to LangGraph state.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import wraps
from inspect import signature
from threading import Lock
from typing import ParamSpec, TypeVar

P = ParamSpec("P")
R = TypeVar("R")

# Explicit extension marker shared by the setter and duplicate-log check.
_TELEMETRY_MARKER = "_telemetry_logged"

OPERATIONS = frozenset(
    {
        "api.request",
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


@dataclass(frozen=True)
class Measurement:
    count: int = 0
    duration_ms_total: float = 0.0


class OperationalMetrics:
    """Thread-safe bounded counters and monotonic elapsed-duration totals."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._values: dict[tuple[str, str, str], Measurement] = {}

    def record(self, operation: str, outcome: str, category: str, duration_ms: float) -> None:
        if operation not in OPERATIONS or outcome not in OUTCOMES or category not in CATEGORIES:
            raise ValueError("Telemetry labels must use the closed vocabulary")
        key = (operation, outcome, category)
        with self._lock:
            previous = self._values.get(key, Measurement())
            self._values[key] = Measurement(
                previous.count + 1, previous.duration_ms_total + max(0.0, duration_ms)
            )

    def snapshot(self) -> dict[tuple[str, str, str], Measurement]:
        with self._lock:
            return dict(self._values)


metrics = OperationalMetrics()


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
            bound = parameters.bind(*args, **kwargs).arguments
            state = bound.get("state") or bound.get("initial_state")
            context = bound.get("context")
            identifiers: dict[str, str | None] = {}
            if isinstance(state, dict):
                identifiers = {key: state.get(key) for key in ("correlation_id", "workflow_id")}
            elif context is not None:
                identifiers = {
                    key: str(value) if value is not None else None
                    for key in ("correlation_id", "workflow_id")
                    if (value := getattr(context, key, None)) is not None
                }
            elif bound.get("workflow_id") is not None:
                identifiers["workflow_id"] = str(bound["workflow_id"])
            with trace_scope(**identifiers):
                started = time.perf_counter()
                outcome, category = "success", "none"
                emit_log = operation != "llm.complete"
                try:
                    result = function(*args, **kwargs)
                    persisted = getattr(result, "values", None)
                    if not isinstance(persisted, dict):
                        persisted = getattr(result, "input_metadata", None)
                    if isinstance(persisted, dict) and "correlation_id" in persisted:
                        identifiers["correlation_id"] = persisted["correlation_id"]
                    status = getattr(result, "status", None)
                    if getattr(status, "value", status) in ("failed", "rejected"):
                        outcome = str(getattr(status, "value", status))
                        if outcome == "failed":
                            category = (
                                "state_conflict"
                                if getattr(result, "error_code", None) == "appointment_overlap"
                                else "internal"
                            )
                    if isinstance(result, dict) and result.get("current_stage") == "rejected":
                        outcome = "rejected"
                    if isinstance(result, dict) and result.get("error"):
                        outcome, category = "failure", "validation"
                    return result
                except Exception as exc:
                    outcome, category = "failure", error_category(exc)
                    if category == "internal" and operation == "llm.complete":
                        emit_log = True
                    if category == "internal" and operation.startswith("retrieval."):
                        category = "retrieval"
                    for cause in _exception_chain(exc):
                        if getattr(cause, _TELEMETRY_MARKER, False):
                            emit_log = False
                    if emit_log:
                        setattr(exc, _TELEMETRY_MARKER, True)
                    raise
                finally:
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
