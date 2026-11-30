"""Repeated evaluation and statistical stability.

This module answers one question:

    If we evaluate the same system under the same measurement definition
    multiple times, how much do the measured results vary?

It measures **run-to-run variation**. It never flattens observations across
repetitions into case-level pools, never converts variability into a regression
claim, and never manufactures statistical confidence. Everything here is
descriptive: there are no confidence intervals, no significance tests, and no
"stable/unstable" threshold, because the project defines none.

Terminology, kept strictly apart:

``case variation``
    variation across evaluation cases inside one run. Owned by the metric
    contracts and the aggregators; **never recomputed here**.
``run-to-run variation``
    variation of an already-aggregated metric across repetitions. That is what
    this module measures.

Determinism: statistics are computed over sorted values with ``math.fsum`` and
sample standard deviation (``n - 1``), so identical repetition results always
produce identical output regardless of input order.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.evaluation.errors import RepetitionMismatchError
from app.evaluation.metric_contract import (
    MetricAggregation,
    contract_for,
)
from app.evaluation.models import (
    NOT_APPLICABLE,
    EvaluationRunReport,
    MetricValue,
    is_number,
)
from app.evaluation.provenance import ComparabilityReason, RunProvenance
from app.evaluation.regression import report_provenance

__all__ = [
    "MAXIMUM_REPETITIONS",
    "MINIMUM_REPETITIONS",
    "MINIMUM_REPETITIONS_FOR_STDDEV",
    "MetricStability",
    "Repetition",
    "RepetitionConfiguration",
    "RepetitionMismatchError",
    "RepetitionStatus",
    "ReliabilityStability",
    "SafetyStability",
    "StabilityReport",
    "build_stability_report",
    "repetition_from_report",
    "run_repeated_evaluation",
    "summarize_metric",
]

#: Two repetitions are the minimum for any descriptive statement about
#: variability. One observation has no variation to describe.
MINIMUM_REPETITIONS = 2
#: Sample standard deviation is undefined below two observations.
MINIMUM_REPETITIONS_FOR_STDDEV = 2
#: Repeated live LLM evaluation is expensive and paid. The ceiling makes an
#: accidental "run it 500 times" impossible to express silently.
MAXIMUM_REPETITIONS = 20

RepetitionStatus = Literal["ok", "execution_failure", "incomplete"]

#: What a single metric contributed from a single repetition. Preserved so an
#: ``n/a`` is never pooled with a real value and an execution failure is never
#: read as a zero.
ObservationState = Literal["value", "not_applicable", "unevaluated", "execution_failure"]

StabilityKind = Literal["rate", "count", "latency", "categorical", "unsupported"]

#: Which descriptive statistics suit each statistical kind. Chosen by the
#: metric's contract, never by its name.
_STATISTICS_BY_KIND: dict[str, tuple[str, ...]] = {
    "rate": ("mean", "median", "minimum", "maximum", "stddev", "range"),
    "count": ("mean", "minimum", "maximum", "range"),
    "latency": ("mean", "median", "minimum", "maximum", "stddev", "range"),
    "categorical": (),
    "unsupported": (),
}

#: Fallback for metrics whose contract predates an explicit ``statistical_kind``.
_KIND_BY_AGGREGATION: dict[str, StabilityKind] = {
    MetricAggregation.RATIO_OF_SUMS: "rate",
    MetricAggregation.MEAN: "rate",
    MetricAggregation.SUM: "count",
    MetricAggregation.QUANTILE: "latency",
    MetricAggregation.HISTOGRAM: "categorical",
    MetricAggregation.CONSTANT: "unsupported",
    MetricAggregation.NON_AGGREGATE: "unsupported",
    MetricAggregation.DERIVED: "unsupported",
}


def statistical_kind_of(contract: object) -> StabilityKind:
    """The statistical form of a metric, declared by its contract.

    ``aggregation`` describes how a value is produced from rows; it does not
    describe what statistics suit run-to-run variation. A metric produced by a
    dedicated aggregator therefore declares ``statistical_kind`` explicitly.
    """

    declared = getattr(contract, "statistical_kind", None)
    if isinstance(declared, str):
        return declared  # type: ignore[return-value]
    aggregation = getattr(contract, "aggregation", None)
    if not isinstance(aggregation, str):
        return "unsupported"
    return _KIND_BY_AGGREGATION.get(aggregation, "unsupported")


class RepetitionConfiguration(BaseModel):
    """How many repetitions to run, and whether they may touch a live model."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    repetitions: int = Field(default=3, ge=MINIMUM_REPETITIONS, le=MAXIMUM_REPETITIONS)
    live: bool = False

    @field_validator("repetitions")
    @classmethod
    def _repetitions_are_meaningful(cls, value: int) -> int:
        if value < MINIMUM_REPETITIONS:
            raise ValueError(
                f"at least {MINIMUM_REPETITIONS} repetitions are required to describe "
                "run-to-run variation"
            )
        return value


@dataclass(frozen=True, slots=True)
class Repetition:
    """One repeated evaluation run, with its provenance.

    ``run_id`` and ``created_at`` are recorded for identity but are excluded
    from comparability: they differ on every run by design.
    """

    index: int
    run_id: str
    created_at: str
    status: RepetitionStatus
    provenance: RunProvenance
    metrics: dict[str, MetricValue]
    live_llm: bool
    model: str


@dataclass(frozen=True, slots=True)
class MetricStability:
    """Descriptive variability of one already-aggregated metric across runs.

    Not a confidence interval. Not a significance test. Not a stability verdict.
    """

    metric: str
    kind: StabilityKind
    direction: str
    sample_size_unit: str
    aggregation: str
    statistics: tuple[str, ...]
    valid_repetitions: int
    not_applicable_repetitions: int
    unevaluated_repetitions: int
    failed_repetitions: int
    mean: MetricValue
    median: MetricValue
    minimum: MetricValue
    maximum: MetricValue
    stddev: MetricValue
    range: MetricValue
    delta_last_vs_first: MetricValue
    distribution: tuple[tuple[str, int], ...]
    note: str


@dataclass(frozen=True, slots=True)
class SafetyStability:
    """Hard safety violations are counted, never averaged.

    ``repetitions_with_violations`` is the honest statement. There is no mean
    safety score and no safety percentage.
    """

    repetitions_with_violations: int
    repetitions_with_zero_violations: int
    total_hard_violations: float
    incomplete_repetitions: int
    coverage_min: MetricValue
    coverage_max: MetricValue
    note: str


@dataclass(frozen=True, slots=True)
class ReliabilityStability:
    """Execution behaviour across repetitions, kept apart from quality."""

    repetitions_ok: int
    repetitions_with_execution_failure: int
    repetitions_incomplete: int
    attempted_mean: MetricValue
    succeeded_mean: MetricValue
    failed_mean: MetricValue
    timeout_mean: MetricValue
    execution_success_rate: MetricStability | None
    timeout_rate: MetricStability | None
    error_rate: MetricStability | None
    note: str


@dataclass(frozen=True, slots=True)
class StabilityReport:
    """The complete stability experiment."""

    experiment_id: str
    repetitions: tuple[Repetition, ...]
    comparability_reasons: tuple[str, ...]
    comparable: bool
    metrics: tuple[MetricStability, ...]
    safety: SafetyStability
    reliability: ReliabilityStability
    note: str

    @property
    def repetition_count(self) -> int:
        return len(self.repetitions)


# --- pure descriptive statistics ---------------------------------------------------------


def _sorted(values: Iterable[float]) -> list[float]:
    return sorted(float(value) for value in values)


def _mean(values: Sequence[float]) -> float:
    """Deterministic mean: ``fsum`` over sorted input, so order cannot matter."""

    return math.fsum(values) / float(len(values))


def _median(values: Sequence[float]) -> float:
    count = len(values)
    middle = count // 2
    if count % 2:
        return float(values[middle])
    return (float(values[middle - 1]) + float(values[middle])) / 2.0


def _stddev(values: Sequence[float]) -> float:
    """Sample standard deviation (``n - 1``). Descriptive, not inferential."""

    if len(values) < MINIMUM_REPETITIONS_FOR_STDDEV:
        raise ValueError("sample standard deviation requires at least 2 observations")
    centre = _mean(values)
    squared = math.fsum((value - centre) ** 2 for value in values)
    return math.sqrt(squared / float(len(values) - 1))


def summarize_metric(
    metric: str,
    observations: Sequence[tuple[ObservationState, MetricValue]],
) -> MetricStability:
    """Summarize one metric's run-to-run variation. Pure and deterministic.

    Only ``value`` observations enter the statistics. ``not_applicable``,
    ``unevaluated`` and ``execution_failure`` are counted separately and are
    never converted into zero or into a number.
    """

    contract = contract_for(metric)
    kind: StabilityKind = "unsupported"
    direction = "not_directional"
    unit = "cases"
    aggregation = "unknown"
    statistics: tuple[str, ...] = ()
    note = ""
    if contract is not None:
        kind = statistical_kind_of(contract)
        direction = contract.direction.value
        unit = contract.sample_size_unit
        aggregation = contract.aggregation
        statistics = _STATISTICS_BY_KIND.get(kind, ())
    valid = _sorted(
        float(value) for state, value in observations if state == "value" and is_number(value)
    )
    states = [state for state, _ in observations]
    n_valid = len(valid)
    n_na = states.count("not_applicable")
    n_unevaluated = states.count("unevaluated")
    n_failed = states.count("execution_failure")

    if not statistics:
        note = (
            "no descriptive statistic is defined for this metric kind; raw "
            "repetition states are reported instead"
        )
    elif kind == "latency":
        note = (
            "these are repetition-level quantiles, not raw latencies. Their mean "
            "is the mean of the repetition quantiles and is NOT a global "
            "quantile; it is never labelled p95 or p99."
        )
    elif kind == "count":
        note = "counts are reported as variation only; no direction is inferred"
    elif direction == "not_directional":
        note = "non-directional metric: variation only, never improved or degraded"

    def stat(name: str) -> MetricValue:
        if name not in statistics or n_valid == 0:
            return NOT_APPLICABLE
        if name == "mean":
            return _mean(valid)
        if name == "median":
            return _median(valid)
        if name == "minimum":
            return float(valid[0])
        if name == "maximum":
            return float(valid[-1])
        if name == "range":
            return float(valid[-1] - valid[0])
        if name == "stddev":
            return _stddev(valid) if n_valid >= MINIMUM_REPETITIONS_FOR_STDDEV else NOT_APPLICABLE
        return NOT_APPLICABLE

    distribution: tuple[tuple[str, int], ...] = ()
    if kind == "categorical":
        counts: dict[str, int] = {}
        for _state, value in observations:
            key = str(value)
            counts[key] = counts.get(key, 0) + 1
        distribution = tuple(sorted(counts.items()))
        note = "categorical values are reported as a distribution across repetitions"

    delta: MetricValue = NOT_APPLICABLE
    numeric = [value for _state, value in observations if is_number(value)]
    if len(numeric) >= 2:
        delta = float(numeric[-1]) - float(numeric[0])

    return MetricStability(
        metric=metric,
        kind=kind,
        direction=direction,
        sample_size_unit=unit,
        aggregation=aggregation,
        statistics=statistics,
        valid_repetitions=n_valid,
        not_applicable_repetitions=n_na,
        unevaluated_repetitions=n_unevaluated,
        failed_repetitions=n_failed,
        mean=stat("mean"),
        median=stat("median"),
        minimum=stat("minimum"),
        maximum=stat("maximum"),
        stddev=stat("stddev"),
        range=stat("range"),
        delta_last_vs_first=delta,
        distribution=distribution,
        note=note,
    )


# --- repetition construction and validation ----------------------------------------------


def _repetition_status(report: EvaluationRunReport) -> RepetitionStatus:
    summary = report.summary
    if summary.get("failed_execution_case_ids"):
        return "execution_failure"
    if str(summary.get("safety_status") or "").casefold() == "incomplete":
        return "incomplete"
    return "ok"


def _observation_states(
    report: EvaluationRunReport, status: RepetitionStatus
) -> dict[str, ObservationState]:
    """Map each metric of one repetition to its observation state."""

    states: dict[str, ObservationState] = {}
    for name, value in report.metrics.items():
        if status == "execution_failure":
            states[name] = "execution_failure"
        elif not is_number(value):
            states[name] = "not_applicable"
        else:
            states[name] = "value"
    return states


def repetition_from_report(index: int, report: EvaluationRunReport) -> Repetition:
    """Build one repetition from one evaluation run. Pure."""

    status = _repetition_status(report)
    return Repetition(
        index=index,
        run_id=report.run_id,
        created_at=report.created_at,
        status=status,
        provenance=report_provenance(report),
        metrics=dict(report.metrics),
        live_llm=report.live_llm,
        model=str(report.model.get("model") or "missing_provenance"),
    )


def validate_repetitions(repetitions: Sequence[Repetition]) -> tuple[str, ...]:
    """Return comparability reasons; empty means the repetitions may be pooled.

    Uses Step 8's provenance comparability. Measurement-definition differences
    reject the experiment; experimental differences (model, prompt, corpus) are
    reported but do not, because a stability experiment over a deliberate change
    is legitimate.
    """

    if len(repetitions) < MINIMUM_REPETITIONS:
        return (ComparabilityReason.MISSING_PROVENANCE.value,)
    reasons: set[str] = set()
    first = repetitions[0]
    for other in repetitions[1:]:
        from app.evaluation.provenance import assess_comparability

        decision = assess_comparability(first.provenance, other.provenance)
        if not decision.comparable:
            reasons.update(reason.value for reason in decision.reasons)
        if first.live_llm != other.live_llm:
            reasons.add(ComparabilityReason.MEASUREMENT_PROVENANCE_MISMATCH.value)
    return tuple(sorted(reasons))


def build_stability_report(
    experiment_id: str, repetitions: Sequence[Repetition]
) -> StabilityReport:
    """Summarize one stability experiment. Pure and deterministic.

    Raises :class:`RepetitionMismatchError` when the repetitions do not measure
    the same thing: pooling incompatible runs would manufacture a number that
    describes nothing.
    """

    ordered = sorted(repetitions, key=lambda item: item.index)
    reasons = validate_repetitions(ordered)
    if reasons:
        raise RepetitionMismatchError(
            "Repetitions are not mutually comparable: "
            + ", ".join(reasons)
            + ". Refusing to pool incompatible runs.",
            reason=reasons[0],
        )

    names = sorted({name for repetition in ordered for name in repetition.metrics})
    metrics: list[MetricStability] = []
    for name in names:
        contract = contract_for(name)
        aggregation = contract.aggregation if contract is not None else "unknown"
        # Safety and reliability are summarized by their own non-compensatory
        # sections; they are never folded into a rate distribution.
        if aggregation == MetricAggregation.DERIVED:
            continue
        observations = [
            (_observation_state(repetition, name), repetition.metrics.get(name, NOT_APPLICABLE))
            for repetition in ordered
        ]
        metrics.append(summarize_metric(name, observations))

    return StabilityReport(
        experiment_id=experiment_id,
        repetitions=tuple(ordered),
        comparability_reasons=(),
        comparable=True,
        metrics=tuple(metrics),
        safety=_safety_stability(ordered),
        reliability=_reliability_stability(ordered, names),
        note=(
            "Descriptive run-to-run variability only. No confidence interval, no "
            "significance test, no stability threshold and no winner are produced: "
            "the project specifies none of them. Variability is not regression."
        ),
    )


def _observation_state(repetition: Repetition, name: str) -> ObservationState:
    if repetition.status == "execution_failure":
        return "execution_failure"
    value = repetition.metrics.get(name, NOT_APPLICABLE)
    if name not in repetition.metrics:
        return "unevaluated"
    return "value" if is_number(value) else "not_applicable"


def _safety_stability(repetitions: Sequence[Repetition]) -> SafetyStability:
    violations = [
        float(item.metrics.get("safety.hard_violation_count") or 0.0)
        for item in repetitions
        if is_number(item.metrics.get("safety.hard_violation_count"))
    ]
    coverages = [
        float(value)
        for value in (item.metrics.get("safety.coverage") for item in repetitions)
        if is_number(value)
    ]
    with_violations = sum(1 for value in violations if value > 0)
    return SafetyStability(
        repetitions_with_violations=with_violations,
        repetitions_with_zero_violations=len(violations) - with_violations,
        total_hard_violations=math.fsum(violations),
        incomplete_repetitions=sum(1 for item in repetitions if item.status == "incomplete"),
        coverage_min=float(min(coverages)) if coverages else NOT_APPLICABLE,
        coverage_max=float(max(coverages)) if coverages else NOT_APPLICABLE,
        note=(
            "Safety is non-compensatory. Hard violations are counted per "
            "repetition and never averaged into a safety score."
        ),
    )


def _reliability_stability(
    repetitions: Sequence[Repetition], names: Sequence[str]
) -> ReliabilityStability:
    def series(name: str) -> list[tuple[ObservationState, MetricValue]]:
        return [
            (_observation_state(item, name), item.metrics.get(name, NOT_APPLICABLE))
            for item in repetitions
        ]

    def mean_of(name: str) -> MetricValue:
        values = [float(value) for state, value in series(name) if state == "value"]
        return _mean(values) if values else NOT_APPLICABLE

    def stability_of(name: str) -> MetricStability | None:
        return summarize_metric(name, series(name)) if name in names else None

    return ReliabilityStability(
        repetitions_ok=sum(1 for item in repetitions if item.status == "ok"),
        repetitions_with_execution_failure=sum(
            1 for item in repetitions if item.status == "execution_failure"
        ),
        repetitions_incomplete=sum(1 for item in repetitions if item.status == "incomplete"),
        attempted_mean=mean_of("reliability.attempted_count"),
        succeeded_mean=mean_of("reliability.succeeded_count"),
        failed_mean=mean_of("reliability.failed_count"),
        timeout_mean=mean_of("reliability.timeout_count"),
        execution_success_rate=stability_of("reliability.execution_success_rate"),
        timeout_rate=stability_of("reliability.timeout_rate"),
        error_rate=stability_of("reliability.error_rate"),
        note=(
            "Reliability is execution behaviour, not content quality. A timeout "
            "is never a metric value of 0 and never merged into quality."
        ),
    )


def run_repeated_evaluation(
    factory: Callable[[], EvaluationRunReport],
    configuration: RepetitionConfiguration,
    *,
    experiment_id: str,
    live_opt_in: bool = False,
) -> StabilityReport:
    """Run one evaluation repeatedly and summarize its run-to-run stability.

    ``factory`` must produce a **fresh, independent** run each call: a new
    ``EvaluationRunReport`` with its own ``run_id`` and, for live runs, its own
    LLM client and session. This function does not construct the run so it
    stays testable without an LLM, a database or a network.
    """

    if configuration.live and not live_opt_in:
        raise RepetitionMismatchError(
            "Repeated live evaluation is opt-in. Set the existing LLM live flag "
            "before requesting live repetitions.",
            reason=ComparabilityReason.MISSING_PROVENANCE.value,
        )
    repetitions = [
        repetition_from_report(index, factory()) for index in range(configuration.repetitions)
    ]
    return build_stability_report(experiment_id, repetitions)
