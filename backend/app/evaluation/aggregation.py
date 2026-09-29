"""Metric aggregation.

Reads metric contracts and turns evaluation rows into metric values. It never
re-derives a metric's meaning from its name, and it never invents a value for
an empty cohort: an empty denominator is ``n/a``.

Separation of responsibility:

* ``metric_contract`` **defines** what a metric means,
* this module **aggregates** rows into those metrics,
* ``reporting`` **renders** the aggregated values.

Only ``MEAN``, ``SUM`` and ``RATIO_OF_SUMS`` are combined here. Every other
aggregation category is produced by a dedicated aggregator (safety gate,
reliability cohorts) or is deliberately not aggregated (diagnostic
observations), and this module must not touch it. Contract metrics of the
row-aggregated kinds are always reported, as ``n/a`` when their cohort is empty,
so a reader can never mistake "nothing to evaluate" for "everything passed".
Metrics without a contract (legacy names) keep the previous behaviour and appear
only when they have rows.
"""

from __future__ import annotations

from collections.abc import Sequence

from app.evaluation.metric_contract import (
    METRIC_CONTRACTS,
    ROW_AGGREGATIONS,
    MetricAggregation,
    contract_for,
    derive_metric,
)
from app.evaluation.models import (
    NOT_APPLICABLE,
    EvaluationRow,
    MetricValue,
    is_number,
)

__all__ = ["NON_AGGREGATE_METRICS", "aggregate_metrics", "sample_sizes"]


def _is_row_aggregated(name: str) -> bool:
    contract = contract_for(name)
    return contract is None or contract.aggregation in ROW_AGGREGATIONS


#: Rows that are per-unit evidence or bookkeeping rather than metrics. They are
#: recorded as observations and failures and are never averaged into
#: ``report.metrics``.
#:
#: Derived from the contract registry so a metric's aggregation category has
#: exactly one source of truth. ``claim_support`` is here deliberately: it is a
#: per-claim **violation observation** emitted only when a claim fails, always
#: with value 0.0. Averaging it produced a meaningless "rate" that read as 0.0
#: whenever anything was wrong and was absent when nothing was.
NON_AGGREGATE_METRICS: frozenset[str] = frozenset(
    name
    for name, contract in METRIC_CONTRACTS.items()
    if contract.aggregation not in ROW_AGGREGATIONS
)


def aggregate_metrics(rows: Sequence[EvaluationRow]) -> dict[str, MetricValue]:
    """Aggregate rows into metric values in deterministic name order.

    Aggregation is **contract-driven**: ``MetricContract`` owns it and no
    configuration value can override it. Rows carrying a pre-2.0.0 metric name
    (historical artifacts) have no contract and are averaged as a documented
    compatibility behaviour; such a name can never be configured for acceptance.

    Micro rates are resolved in a second pass so their source counts are
    already aggregated. Nothing is aggregated twice: a per-case rate row is
    never averaged into a metric whose contract says ``ratio_of_sums``.
    """

    grouped: dict[str, list[float]] = {}
    row_names: set[str] = set()
    for _case_id, _evaluator, item in rows:
        name = item.metric
        if not _is_row_aggregated(name):
            continue
        row_names.add(name)
        if is_number(item.value):
            grouped.setdefault(name, []).append(float(item.value))

    metrics: dict[str, MetricValue] = {}
    derived: list[str] = []
    # Contract metrics first, in registry order, so every row-aggregated one is
    # always reported. Categories produced elsewhere (safety gate, reliability
    # cohorts) or deliberately not aggregated (diagnostics) are skipped entirely
    # here: their producers merge them in, and a diagnostic must never appear as
    # a quality metric with an invented value.
    for name in METRIC_CONTRACTS:
        contract = METRIC_CONTRACTS[name]
        if contract.aggregation not in ROW_AGGREGATIONS:
            continue
        if contract.aggregation == MetricAggregation.RATIO_OF_SUMS:
            derived.append(name)
            continue
        metrics[name] = _combine(name, grouped.get(name) or [])
    # Then metrics with no contract, which appear only when they have rows.
    for name in sorted(row_names - set(METRIC_CONTRACTS)):
        metrics[name] = _combine(name, grouped.get(name) or [])
    # Derived micro rates resolve last: their sources are already aggregated.
    for name in derived:
        metrics[name] = derive_metric(name, metrics)
    return metrics


def sample_sizes(rows: Sequence[EvaluationRow]) -> dict[str, int]:
    """Numeric rows behind each metric, for metrics whose ``n`` is a row count.

    ``ratio_of_sums`` metrics are excluded on purpose: their honest ``n`` is the
    summed denominator, which ``metric_contract.denominator_of`` supplies at
    render time. Reporting a case count for a claim-level micro rate would be
    misleading.
    """

    counts: dict[str, int] = {}
    for _case_id, _evaluator, item in rows:
        name = item.metric
        if not _is_row_aggregated(name) or not is_number(item.value):
            continue
        contract = contract_for(name)
        if contract is not None and contract.aggregation == MetricAggregation.RATIO_OF_SUMS:
            continue
        counts[name] = counts.get(name, 0) + 1
    return dict(sorted(counts.items()))


def _combine(name: str, values: list[float]) -> MetricValue:
    """Combine one metric's rows, or ``n/a`` when it has none."""

    contract = contract_for(name)
    if not values:
        return NOT_APPLICABLE
    if contract is not None:
        if contract.aggregation == MetricAggregation.SUM:
            return float(sum(values))
        return float(sum(values)) / float(len(values))
    # Historical artifact rows carry pre-2.0.0 names with no contract. Averaging
    # them is the documented compatibility behaviour; they can never be
    # configured for acceptance.
    return float(sum(values)) / float(len(values))
