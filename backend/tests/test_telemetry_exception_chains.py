"""Offline exception telemetry contracts; run with --noconftest."""

import logging

import pytest

from app.core import observability


class TelemetryError(Exception):
    """Synthetic error with the same classification attributes as domain errors."""

    def __init__(self, code: str = "", status: int | None = None) -> None:
        super().__init__("private payload must not enter telemetry")
        self.error_code = code
        self.status_code = status


def chain_with_cause(error: Exception, cause: Exception) -> Exception:
    error.__cause__ = cause
    return error


@pytest.fixture(name="isolated_metrics")
def telemetry_registry(monkeypatch: pytest.MonkeyPatch) -> observability.OperationalMetrics:
    registry = observability.OperationalMetrics()
    monkeypatch.setattr(observability, "metrics", registry)
    return registry


@pytest.mark.parametrize(
    ("code", "status", "expected"),
    [
        ("", None, "internal"),
        ("idempotency_schema_llm", 401, "idempotency_conflict"),
        ("schema_llm", 401, "structured_output"),
        ("llm_backend_unavailable", 401, "provider"),
        ("backend_unavailable_knowledge", 401, "dependency_unavailable"),
        ("knowledge", 401, "retrieval"),
        ("", 401, "authorization"),
        ("", 403, "authorization"),
        ("", 404, "not_found"),
        ("", 409, "state_conflict"),
        ("", 400, "validation"),
        ("", 422, "validation"),
        ("database_constraint_violation", None, "database"),
        ("transaction_retryable", None, "database"),
    ],
)
def test_ordinary_category_precedence(code: str, status: int | None, expected: str) -> None:
    assert observability.error_category(TelemetryError(code, status)) == expected


@pytest.mark.parametrize(
    ("code", "status", "expected"),
    [
        ("", None, "dependency_timeout"),
        ("backend_unavailable", 401, "dependency_timeout"),
        ("schema", 401, "structured_output"),
        ("llm_backend_unavailable", None, "provider"),
        ("", 401, "authorization"),
    ],
)
def test_recognized_outer_category_precedes_timeout_cause(
    code: str, status: int | None, expected: str
) -> None:
    error = chain_with_cause(TelemetryError(code, status), TimeoutError())
    assert observability.error_category(error) == expected


@pytest.mark.parametrize("length", [1, 10, 5000])
def test_unknown_wrappers_inherit_cause_without_recursion(length: int) -> None:
    error: Exception = TimeoutError()
    for _ in range(length):
        error = chain_with_cause(RuntimeError(), error)
    assert observability.error_category(error) == "dependency_timeout"


@pytest.mark.parametrize(
    ("cause_code", "cause_status", "expected"),
    [
        ("", None, "dependency_timeout"),
        ("", 401, "dependency_unavailable"),
        ("llm", None, "dependency_unavailable"),
    ],
)
def test_backend_unavailable_does_not_inherit_non_timeout_categories(
    cause_code: str, cause_status: int | None, expected: str
) -> None:
    cause = chain_with_cause(TelemetryError(cause_code, cause_status), TimeoutError())
    error = chain_with_cause(TelemetryError("backend_unavailable"), cause)
    # An unclassified cause reaches the timeout; recognized categories stop it.
    assert observability.error_category(error) == expected


def test_nested_backend_unavailable_preserves_timeout() -> None:
    error = chain_with_cause(
        TelemetryError("backend_unavailable"),
        chain_with_cause(TelemetryError("backend_unavailable"), TimeoutError()),
    )
    assert observability.error_category(error) == "dependency_timeout"


@pytest.mark.parametrize(
    ("kind", "expected"),
    [
        ("unknown", "internal"),
        ("timeout", "dependency_timeout"),
        ("backend", "dependency_unavailable"),
    ],
)
@pytest.mark.parametrize("cycle_size", [1, 2])
def test_cycles_terminate_with_a_closed_category(kind: str, expected: str, cycle_size: int) -> None:
    error: Exception
    if kind == "timeout":
        error = TimeoutError()
    elif kind == "backend":
        error = TelemetryError("backend_unavailable")
    else:
        error = RuntimeError()
    if cycle_size == 1:
        error.__cause__ = error
    else:
        error.__cause__ = chain_with_cause(RuntimeError(), error)
    assert observability.error_category(error) == expected
    assert expected in observability.CATEGORIES


@pytest.mark.parametrize("cycle_size", [0, 1, 2])
@pytest.mark.parametrize("already_logged", [False, True])
def test_observed_failure_preserves_exception_context_and_log_policy(
    cycle_size: int,
    already_logged: bool,
    monkeypatch: pytest.MonkeyPatch,
    isolated_metrics: observability.OperationalMetrics,
    caplog: pytest.LogCaptureFixture,
) -> None:
    error = TimeoutError("private payload must not enter telemetry")
    cause = RuntimeError()
    if cycle_size == 1:
        error.__cause__ = error
        cause = error
    else:
        error.__cause__ = cause
        if cycle_size == 2:
            cause.__cause__ = error
    if already_logged:
        monkeypatch.setattr(cause, "_telemetry_logged", True, raising=False)

    @observability.observed("workflow.start")
    def fail(state: dict[str, str]) -> None:
        assert observability.trace_context.get()["workflow_id"] == state["workflow_id"]
        raise error

    with observability.trace_scope(correlation_id="outer"):
        outer = observability.trace_context.get()
        with (
            caplog.at_level(logging.WARNING, logger=observability.__name__),
            pytest.raises(TimeoutError) as caught,
        ):
            fail({"workflow_id": "synthetic-workflow", "correlation_id": "inner"})
        assert caught.value is error
        assert observability.trace_context.get() is outer

    measurements = isolated_metrics.snapshot()
    assert set(measurements) == {("workflow.start", "failure", "dependency_timeout")}
    assert measurements[("workflow.start", "failure", "dependency_timeout")].count == 1
    records = [record for record in caplog.records if record.name == observability.__name__]
    assert len(records) == (0 if already_logged else 1)
    if records:
        assert records[0].getMessage() == "Operation completed"
        assert records[0].workflow_id == "synthetic-workflow"
        assert records[0].correlation_id == "inner"
        assert records[0].exc_info is None
        assert "private payload" not in str(records[0].__dict__)


def test_nested_boundaries_count_each_operation_but_log_once(
    isolated_metrics: observability.OperationalMetrics, caplog: pytest.LogCaptureFixture
) -> None:
    error = RuntimeError("private payload")
    error.__cause__ = error

    @observability.observed("workflow.resume")
    def inner() -> None:
        raise error

    @observability.observed("workflow.start")
    def outer() -> None:
        inner()

    with (
        caplog.at_level(logging.WARNING, logger=observability.__name__),
        pytest.raises(RuntimeError) as caught,
    ):
        outer()
    assert caught.value is error
    measurements = isolated_metrics.snapshot()
    assert set(measurements) == {
        ("workflow.start", "failure", "internal"),
        ("workflow.resume", "failure", "internal"),
    }
    assert all(value.count == 1 for value in measurements.values())
    assert len(caplog.records) == 1


def test_success_preserves_result_and_context(
    isolated_metrics: observability.OperationalMetrics,
) -> None:
    result = object()

    @observability.observed("workflow.start")
    def succeed() -> object:
        return result

    with observability.trace_scope(correlation_id="outer"):
        outer = observability.trace_context.get()
        assert succeed() is result
        assert observability.trace_context.get() is outer
    assert isolated_metrics.snapshot()[("workflow.start", "success", "none")].count == 1


def test_long_observed_chain_preserves_failure_and_suppresses_duplicate_log(
    monkeypatch: pytest.MonkeyPatch,
    isolated_metrics: observability.OperationalMetrics,
    caplog: pytest.LogCaptureFixture,
) -> None:
    cause = TimeoutError()
    monkeypatch.setattr(cause, "_telemetry_logged", True, raising=False)
    error: Exception = cause
    for _ in range(5000):
        error = chain_with_cause(RuntimeError(), error)

    @observability.observed("workflow.start")
    def fail() -> None:
        raise error

    with (
        caplog.at_level(logging.WARNING, logger=observability.__name__),
        pytest.raises(RuntimeError) as caught,
    ):
        fail()
    assert caught.value is error
    assert not caplog.records
    measurements = isolated_metrics.snapshot()
    assert measurements[("workflow.start", "failure", "dependency_timeout")].count == 1
