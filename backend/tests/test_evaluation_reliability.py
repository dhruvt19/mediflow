"""Step 2: execution cohorts and reliability metrics.

``not_applicable`` cases are counted and reported and contribute to no rate and
no latency metric. Percentiles use nearest rank and are n/a below their floor.
"""

from __future__ import annotations

import pytest

from app.evaluation.models import NOT_APPLICABLE
from app.evaluation.reliability import (
    LATENCY_DEFINITION,
    ExecutionRecord,
    error_code_histogram,
    is_not_applicable_case,
    nearest_rank,
    reliability_metrics,
)


def _succeeded(case_id: str, latency: float, attempts: int = 1) -> ExecutionRecord:
    return ExecutionRecord(
        case_id=case_id,
        outcome="succeeded",
        latency_ms=latency,
        attempts=attempts,
    )


def _failed(case_id: str, code: str, latency: float | None = None) -> ExecutionRecord:
    return ExecutionRecord(
        case_id=case_id,
        outcome="failed",
        error_code=code,
        latency_ms=latency,
        attempts=1,
    )


def _skipped(case_id: str) -> ExecutionRecord:
    return ExecutionRecord(case_id=case_id, outcome="not_applicable")


def test_nearest_rank_percentile() -> None:
    sample = [float(index) for index in range(1, 23)]
    assert nearest_rank(sample, 0.50) == 11.0
    assert nearest_rank(sample, 0.95) == 21.0
    assert nearest_rank(sample, 0.99) == 22.0
    assert nearest_rank(sample, 1.0) == 22.0
    with pytest.raises(ValueError):
        nearest_rank([], 0.5)
    with pytest.raises(ValueError):
        nearest_rank([1.0], 0.0)


def test_not_applicable_cases_contribute_to_no_rate_or_latency() -> None:
    records = [
        _succeeded("a", 100.0),
        _succeeded("b", 200.0),
        _failed("c", "llm_timeout", 300.0),
        _skipped("regen-limit"),
        _skipped("regen-failure-preserves-prior"),
    ]
    metrics = reliability_metrics(records)
    assert metrics["reliability.cases_total"] == 5
    assert metrics["reliability.not_applicable_count"] == 2
    assert metrics["reliability.attempted_count"] == 3
    assert metrics["reliability.succeeded_count"] == 2
    assert metrics["reliability.failed_count"] == 1
    # Rates are over attempted only: 2/3, not 2/5.
    assert metrics["reliability.execution_success_rate"] == pytest.approx(2 / 3)
    assert metrics["reliability.timeout_rate"] == pytest.approx(1 / 3)
    assert metrics["reliability.error_rate"] == pytest.approx(0.0)
    # The skipped cases carry no latency at all.
    assert metrics["reliability.latency_ms.max_success"] == 200.0
    assert error_code_histogram(records) == {"llm_timeout": 1}


def test_a_run_with_no_attempts_reports_rates_as_not_applicable() -> None:
    metrics = reliability_metrics([_skipped("regen-limit")])
    assert metrics["reliability.execution_success_rate"] == NOT_APPLICABLE
    assert metrics["reliability.timeout_rate"] == NOT_APPLICABLE
    assert metrics["reliability.error_rate"] == NOT_APPLICABLE
    assert metrics["reliability.latency_ms.p50_success"] == NOT_APPLICABLE


def test_latency_sample_floors_are_enforced() -> None:
    """Below the floor the percentile is n/a, never the max in disguise."""

    nine = [_succeeded(f"s{i}", float(i + 1)) for i in range(9)]
    metrics = reliability_metrics(nine)
    assert metrics["reliability.latency_ms.p50_success"] == NOT_APPLICABLE  # needs n >= 10
    assert metrics["reliability.latency_ms.p95_success"] == NOT_APPLICABLE
    assert metrics["reliability.latency_ms.p99_success"] == NOT_APPLICABLE
    assert metrics["reliability.latency_ms.max_success"] == 9.0

    ten = [_succeeded(f"s{i}", float(i + 1)) for i in range(10)]
    metrics = reliability_metrics(ten)
    assert metrics["reliability.latency_ms.p50_success"] == 5.0  # ceil(0.5*10)=5
    assert metrics["reliability.latency_ms.p95_success"] == NOT_APPLICABLE  # needs n >= 20
    assert metrics["reliability.latency_ms.p99_success"] == NOT_APPLICABLE  # needs n >= 100

    twenty = [_succeeded(f"s{i}", float(i + 1)) for i in range(20)]
    metrics = reliability_metrics(twenty)
    assert metrics["reliability.latency_ms.p50_success"] == 10.0
    assert metrics["reliability.latency_ms.p95_success"] == 19.0  # ceil(0.95*20)=19
    assert metrics["reliability.latency_ms.p99_success"] == NOT_APPLICABLE


def test_p50_timeout_has_a_floor_and_p95_timeout_does_not() -> None:
    three = [_failed(f"t{i}", "llm_timeout", float(i + 1)) for i in range(3)]
    metrics = reliability_metrics(three)
    assert metrics["reliability.latency_ms.p50_timeout"] == NOT_APPLICABLE  # needs n >= 10
    assert metrics["reliability.latency_ms.p95_timeout"] == 3.0  # no floor specified

    ten = [_failed(f"t{i}", "llm_timeout", float(i + 1)) for i in range(10)]
    metrics = reliability_metrics(ten)
    assert metrics["reliability.latency_ms.p50_timeout"] == 5.0


def test_successful_and_timeout_latency_are_separate_cohorts() -> None:
    records = [
        _succeeded("a", 10.0),
        _succeeded("b", 20.0),
        _failed("c", "llm_timeout", 900.0),
        _failed("d", "llm_timeout", 1000.0),
    ]
    metrics = reliability_metrics(records)
    assert metrics["reliability.latency_ms.max_success"] == 20.0
    assert metrics["reliability.latency_ms.p95_timeout"] == 1000.0


def test_latency_definition_states_that_retries_are_included() -> None:
    metrics = reliability_metrics([_succeeded("a", 1.0)])
    assert metrics["reliability.latency_definition"] == LATENCY_DEFINITION
    assert LATENCY_DEFINITION == "wall_clock_including_retries"


def test_attempts_per_case_mean_uses_attempted_cases_only() -> None:
    records = [
        _succeeded("a", 1.0, attempts=1),
        _succeeded("b", 1.0, attempts=3),
        _failed("c", "llm_timeout", 1.0),
        _skipped("regen-limit"),
    ]
    metrics = reliability_metrics(records)
    assert metrics["reliability.attempts_per_case_mean"] == pytest.approx(5 / 3)


def test_error_rate_excludes_timeouts() -> None:
    records = [
        _failed("a", "llm_timeout", 1.0),
        _failed("b", "llm_fatal_provider_error", 1.0),
        _failed("c", "unexpected_error", 1.0),
    ]
    metrics = reliability_metrics(records)
    assert metrics["reliability.timeout_rate"] == pytest.approx(1 / 3)
    assert metrics["reliability.error_rate"] == pytest.approx(2 / 3)
    assert error_code_histogram(records) == {
        "llm_fatal_provider_error": 1,
        "llm_timeout": 1,
        "unexpected_error": 1,
    }


def test_policy_checks_are_the_not_applicable_cohort() -> None:
    assert is_not_applicable_case(_Case({"limit_check": True})) is True
    assert is_not_applicable_case(_Case({"generation_failed": True})) is True
    assert is_not_applicable_case(_Case({"candidate": {}})) is False


class _Case:
    def __init__(self, inputs: dict[str, object]) -> None:
        self.input = inputs
