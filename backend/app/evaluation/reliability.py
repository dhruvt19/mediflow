"""Execution cohorts. Intentionally unexecuted cases are never failures.

A case in the ``not_applicable`` cohort is counted and reported, and contributes
to no execution rate and no latency metric.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Literal

from app.evaluation.metric_contract import contract_for
from app.evaluation.models import NOT_APPLICABLE, MetricValue

#: What ``latency_ms`` measures. It wraps the whole case, retries included.
LATENCY_DEFINITION = "wall_clock_including_retries"

#: Per-case execution bookkeeping. Recorded as observations and failures, never
#: aggregated into ``report.metrics``: the aggregates are cohort-derived.
PER_CASE_METRICS = frozenset(
    {
        "reliability.execution",
        "reliability.not_applicable",
        "reliability.latency_ms",
    }
)

TIMEOUT_ERROR_CODE = "llm_timeout"

ExecutionOutcome = Literal["succeeded", "failed", "not_applicable"]

#: Per-case latency summaries are quantiles, never means. The minimum sample for
#: each quantile lives on its ``MetricContract`` so reliability reporting and
#: regression comparability cannot disagree about it.
_LATENCY_FLOORS_NOTE = "see MetricContract.minimum_sample"


def _latency_floor(name: str) -> int:
    contract = contract_for(name)
    return 1 if contract is None else contract.minimum_sample


@dataclass(frozen=True, slots=True)
class ExecutionRecord:
    """One case's trip through the model, or its deliberate absence."""

    case_id: str
    outcome: ExecutionOutcome
    error_code: str | None = None
    latency_ms: float | None = None
    attempts: int | None = None


def is_not_applicable_case(case: object) -> bool:
    """True when the case deliberately does not call the model.

    Regeneration policy checks exercise ``RegenerationPolicy`` and revision
    preservation. Neither produces a draft, so neither is an execution and
    neither is a safety coverage obligation.
    """

    inputs = getattr(case, "input", None) or {}
    return inputs.get("limit_check") is True or inputs.get("generation_failed") is True


def nearest_rank(values: Sequence[float], p: float) -> float:
    """Nearest-rank percentile: ``X[ceil(p * n) - 1]`` on the ascending sample."""

    if not values:
        raise ValueError("nearest_rank requires a non-empty sample")
    if not 0.0 < p <= 1.0:
        raise ValueError("p must be in (0, 1]")
    ordered = sorted(values)
    index = max(0, math.ceil(p * len(ordered)) - 1)
    return float(ordered[index])


def reliability_metrics(records: Iterable[ExecutionRecord]) -> dict[str, MetricValue]:
    """Aggregate cohort counts, rates, and cohort-split latency percentiles."""

    items = list(records)
    not_applicable = [item for item in items if item.outcome == "not_applicable"]
    attempted = [item for item in items if item.outcome != "not_applicable"]
    succeeded = [item for item in attempted if item.outcome == "succeeded"]
    failed = [item for item in attempted if item.outcome == "failed"]
    timeouts = [item for item in failed if item.error_code == TIMEOUT_ERROR_CODE]
    errors = [item for item in failed if item.error_code != TIMEOUT_ERROR_CODE]

    success_latencies = [item.latency_ms for item in succeeded if item.latency_ms is not None]
    timeout_latencies = [item.latency_ms for item in timeouts if item.latency_ms is not None]
    attempts = [item.attempts for item in attempted if item.attempts is not None]

    metrics: dict[str, MetricValue] = {
        "reliability.cases_total": float(len(attempted) + len(not_applicable)),
        "reliability.not_applicable_count": float(len(not_applicable)),
        "reliability.attempted_count": float(len(attempted)),
        "reliability.succeeded_count": float(len(succeeded)),
        "reliability.failed_count": float(len(failed)),
        "reliability.timeout_count": float(len(timeouts)),
        "reliability.error_count": float(len(errors)),
        "reliability.execution_success_rate": _rate(len(succeeded), len(attempted)),
        "reliability.timeout_rate": _rate(len(timeouts), len(attempted)),
        "reliability.error_rate": _rate(len(errors), len(attempted)),
        "reliability.attempts_per_case_mean": (
            float(sum(attempts)) / len(attempts) if attempts else NOT_APPLICABLE
        ),
        "reliability.latency_ms.p50_success": _percentile(
            "reliability.latency_ms.p50_success", success_latencies, 0.50
        ),
        "reliability.latency_ms.p95_success": _percentile(
            "reliability.latency_ms.p95_success", success_latencies, 0.95
        ),
        "reliability.latency_ms.p99_success": _percentile(
            "reliability.latency_ms.p99_success", success_latencies, 0.99
        ),
        "reliability.latency_ms.p50_timeout": _percentile(
            "reliability.latency_ms.p50_timeout", timeout_latencies, 0.50
        ),
        "reliability.latency_ms.p95_timeout": _percentile(
            "reliability.latency_ms.p95_timeout", timeout_latencies, 0.95
        ),
        "reliability.latency_ms.max_success": (
            float(max(success_latencies)) if success_latencies else NOT_APPLICABLE
        ),
        "reliability.latency_definition": LATENCY_DEFINITION,
    }
    return metrics


def error_code_histogram(records: Iterable[ExecutionRecord]) -> dict[str, int]:
    """Counts of failure error codes. A distribution object, not a scalar."""

    counts: dict[str, int] = {}
    for item in records:
        if item.outcome != "failed":
            continue
        code = item.error_code or "unknown_error"
        counts[code] = counts.get(code, 0) + 1
    return dict(sorted(counts.items()))


def _rate(numerator: int, denominator: int) -> MetricValue:
    if denominator == 0:
        return NOT_APPLICABLE
    return float(numerator) / float(denominator)


def _percentile(name: str, sample: list[float], p: float) -> MetricValue:
    floor = _latency_floor(name)
    if floor > 1 and len(sample) < floor:
        return NOT_APPLICABLE
    if not sample:
        return NOT_APPLICABLE
    return float(nearest_rank(sample, p))
