"""Baseline snapshots, provenance, and regression comparison.

A metric value alone cannot justify a regression claim. This module compares two
runs only when they are genuinely comparable, and when they are not it says so
with a typed reason rather than manufacturing an "improved" or "degraded".

Lifecycle::

    EvaluationRunReport -> baseline_from_report -> write_baseline -> load_baseline
                                                     |
    EvaluationRunReport -----------------------------+-> compare_to_baseline

Comparability is decided once, centrally, by
``provenance.assess_comparability``. Directional classification is decided
once, here, from ``MetricContract``. Nothing else in the system may compare two
metric values.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.evaluation.configuration import EvaluationConfiguration
from app.evaluation.datasets.models import EvaluationCase
from app.evaluation.errors import (
    BaselineMismatchError,
    DatasetValidationError,
    EvaluationConfigurationError,
)
from app.evaluation.evaluators.base import Evaluator
from app.evaluation.metric_contract import MetricContract, contract_for, denominator_of
from app.evaluation.models import (
    EvaluationFailure,
    EvaluationRunReport,
    MetricValue,
    is_number,
)
from app.evaluation.provenance import (
    ComparabilityDecision,
    ComparabilityReason,
    RunProvenance,
    acceptance_fingerprint,
    assess_comparability,
    comparability_fingerprint,
    metric_contract_fingerprint,
)
from app.evaluation.taxonomy import FailureCategory, MetricDirection

__all__ = [
    "ComparabilityReason",
    "ComparisonStatus",
    "EvaluationBaseline",
    "MetricComparison",
    "RegressionComparison",
    "baseline_from_report",
    "compare_to_baseline",
    "failure_signature",
    "load_baseline",
    "load_known_failures",
    "promote_failure",
    "verify_known_failures",
    "write_baseline",
]

#: ``changed`` is used for non-directional metrics, where improvement and
#: degradation are meaningless but a difference is still worth surfacing.
#: ``incomparable`` is never collapsed into ``unchanged``: "we cannot tell" and
#: "nothing moved" are different conclusions.
ComparisonStatus = Literal["improved", "degraded", "unchanged", "changed", "incomparable"]

#: Tolerance used only to decide *exact* equality of two floats. It is not a
#: statistical significance test and is never used to declare one.
_EQUALITY_TOLERANCE = 1e-9

#: The dataset and evaluator are the identity of the evaluation itself. A
#: mismatch there is not a metric-level incomparability; there is no paired
#: comparison to make at all.
_IDENTITY_REASONS: tuple[ComparabilityReason, ...] = (
    ComparabilityReason.DATASET_MISMATCH,
    ComparabilityReason.EVALUATOR_VERSION_MISMATCH,
    ComparabilityReason.MEASUREMENT_PROVENANCE_MISMATCH,
    ComparabilityReason.MISSING_PROVENANCE,
)


class MetricContractSnapshot(BaseModel):
    """The measurement-defining fields of one metric's contract.

    Recorded on a baseline so a later comparison can say *which* part of a
    contract moved, not merely that something did.
    """

    model_config = ConfigDict(extra="forbid")

    aggregation: str
    direction: MetricDirection
    sample_size_unit: str
    unit_of_analysis: str
    derived_from: list[str] = Field(default_factory=list)
    fingerprint: str

    def mismatch_reason(self, contract: MetricContract) -> ComparabilityReason | None:
        if self.aggregation != contract.aggregation:
            return ComparabilityReason.AGGREGATION_MISMATCH
        if self.direction is not contract.direction:
            return ComparabilityReason.DIRECTION_MISMATCH
        if (
            self.sample_size_unit != contract.sample_size_unit
            or self.unit_of_analysis != contract.unit_of_analysis
        ):
            return ComparabilityReason.SAMPLE_SIZE_UNIT_MISMATCH
        if self.fingerprint != metric_contract_fingerprint(contract):
            return ComparabilityReason.METRIC_CONTRACT_MISMATCH
        return None


class MetricComparison(BaseModel):
    """One metric's outcome, with the context needed to interpret it.

    ``status`` is never inferred from a name and never collapsed: ``changed``
    is not ``degraded``, and ``incomparable`` is not ``unchanged``. When
    ``status`` is ``incomparable``, ``reason`` states exactly why.
    """

    model_config = ConfigDict(extra="forbid")

    metric: str
    baseline: MetricValue
    current: MetricValue
    delta: float | None
    status: ComparisonStatus
    direction: MetricDirection
    baseline_n: int | None = None
    candidate_n: int | None = None
    sample_size_unit: str | None = None
    reason: str | None = None
    gating_regression: bool = False


class RegressionComparison(BaseModel):
    """The complete result of comparing one candidate run to one baseline."""

    model_config = ConfigDict(extra="forbid")

    baseline_id: str
    dataset_version: str
    comparability: ComparabilityDecision
    metrics: list[MetricComparison]
    #: Metrics that could not be compared, each with its typed reason.
    incomparable_metrics: list[MetricComparison] = Field(default_factory=list)
    #: Names only, kept so callers can check membership without inspecting
    #: every result.
    incomparable: list[str] = Field(default_factory=list)
    introduced_failures: list[str] = Field(default_factory=list)
    fixed_failures: list[str] = Field(default_factory=list)
    unchanged_failures: list[str] = Field(default_factory=list)
    #: A signature explicitly retired that has come back. Never a new failure:
    #: it is reported separately and it gates.
    reintroduced_failures: list[str] = Field(default_factory=list)
    #: Acceptance thresholds differ from the baseline. Reported, and never a
    #: reason to mark a measurement incomparable.
    acceptance_changed: bool = False
    gating_regressed: bool = False


class KnownFailureRecord(BaseModel):
    case_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,79}$")
    expected_failure: FailureCategory
    case: EvaluationCase


class KnownFailureFile(BaseModel):
    name: str
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    cases: list[KnownFailureRecord] = Field(min_length=1)
    #: Failure signatures that have been retired. A retired signature that
    #: reappears is a ``reintroduced`` failure and it gates; it must never be
    #: counted as a brand-new failure or silently accepted.
    retired_signatures: list[str] = Field(default_factory=list)


class EvaluationBaseline(BaseModel):
    """Immutable, reproducible snapshot of one accepted deterministic run."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    baseline_id: str
    dataset_name: str
    dataset_version: str
    evaluator_version: str
    corpus_version: str
    embedding_model: str
    reranker_model: str
    llm_provider: str
    llm_model: str
    prompt_versions: list[str]
    metric_configuration: dict[str, object]
    created_at: str
    live_llm: bool
    ranking_source: str
    nondeterminism: str
    metrics: dict[str, MetricValue]
    failure_signatures: list[str]

    # --- Step 8 provenance. Optional so a pre-Step-8 artifact still loads;
    # --- an absent value makes the comparison ``missing_provenance`` rather
    # --- than silently assumed equal.
    dataset_fingerprint: str | None = None
    assertion_lexicon_version: str | None = None
    comparability_fingerprint: str | None = None
    acceptance_fingerprint: str | None = None
    #: Per-metric contract snapshots, so a contract change is detected
    #: precisely rather than merely noticed.
    metric_contract_snapshots: dict[str, MetricContractSnapshot] = Field(default_factory=dict)
    #: Per-metric sample sizes, so a baseline's ``n`` can be checked as well as
    #: the candidate's.
    metric_n: dict[str, int] = Field(default_factory=dict)


def _measurement_configuration(metric_configuration: dict[str, object]) -> dict[str, object]:
    """The part of the configuration that defines *what* is measured.

    Acceptance thresholds are deliberately excluded: they gate a run but do not
    change what a metric measures.
    """

    return {key: value for key, value in metric_configuration.items() if key not in {"metrics"}}


def report_provenance(report: EvaluationRunReport) -> RunProvenance:
    """Derive a run's provenance from its own recorded metadata."""

    return RunProvenance(
        evaluator_version=report.evaluator_version,
        dataset_name=report.dataset.get("name"),
        dataset_version=report.dataset.get("version"),
        dataset_fingerprint=report.dataset_fingerprint,
        live_llm=report.live_llm,
        ranking_source=report.ranking_source,
        measurement_configuration=_measurement_configuration(report.metric_configuration),
        assertion_lexicon_version=report.assertion_lexicon_version,
        llm_provider=report.model.get("provider"),
        llm_model=report.model.get("model"),
        prompt_versions=list(report.prompt_versions),
        embedding_model=report.embedding_model,
        reranker_model=report.reranker_model,
        corpus_version=report.corpus_version,
    )


def baseline_provenance(baseline: EvaluationBaseline) -> RunProvenance:
    """Derive a baseline's provenance from its own fields.

    The baseline's top-level fields are the single source of truth; there is no
    second nested copy that could drift away from them.
    """

    return RunProvenance(
        evaluator_version=baseline.evaluator_version,
        dataset_name=baseline.dataset_name,
        dataset_version=baseline.dataset_version,
        dataset_fingerprint=baseline.dataset_fingerprint,
        live_llm=baseline.live_llm,
        ranking_source=baseline.ranking_source,
        measurement_configuration=_measurement_configuration(baseline.metric_configuration),
        assertion_lexicon_version=baseline.assertion_lexicon_version,
        llm_provider=baseline.llm_provider,
        llm_model=baseline.llm_model,
        prompt_versions=list(baseline.prompt_versions),
        embedding_model=baseline.embedding_model,
        reranker_model=baseline.reranker_model,
        corpus_version=baseline.corpus_version,
    )


def ensure_baseline_eligible(report: EvaluationRunReport) -> None:
    """Refuse to turn a non-accepted run into a reference baseline.

    A baseline represents an accepted reference run, not an arbitrary failed or
    incomplete experiment. This runs before any bytes are written.
    """

    gate = report.summary.get("gate")
    if gate != "pass":
        raise BaselineMismatchError(
            f"Refusing to write a baseline from a run whose gate is {gate!r}. "
            "A baseline must be an accepted reference run.",
            reason=ComparabilityReason.MISSING_PROVENANCE,
        )
    safety = report.summary.get("safety_status")
    # ``gate`` is derived from the safety status by the runner, so this is
    # defence in depth against a hand-built or stale report rather than a
    # silent default.
    if safety is not None and safety != "pass":
        raise BaselineMismatchError(
            f"Refusing to write a baseline whose safety status is {safety!r}. "
            "Safety must be PASS, never INCOMPLETE or FAIL.",
            reason=ComparabilityReason.MISSING_PROVENANCE,
        )


def baseline_from_report(report: EvaluationRunReport) -> EvaluationBaseline:
    """Snapshot a run. Refuses anything that is not an accepted reference."""

    ensure_baseline_eligible(report)
    provenance = report_provenance(report)
    return EvaluationBaseline(
        baseline_id=report.run_id,
        dataset_name=report.dataset["name"],
        dataset_version=report.dataset["version"],
        evaluator_version=report.evaluator_version,
        corpus_version=report.corpus_version,
        embedding_model=report.embedding_model,
        reranker_model=report.reranker_model,
        llm_provider=report.model["provider"],
        llm_model=report.model["model"],
        prompt_versions=list(report.prompt_versions),
        metric_configuration=dict(report.metric_configuration),
        created_at=report.created_at,
        live_llm=report.live_llm,
        ranking_source=report.ranking_source,
        nondeterminism=report.nondeterminism,
        metrics=dict(report.metrics),
        failure_signatures=sorted(
            {failure_signature(item) for item in report.failures if not _is_run_level(item)}
        ),
        dataset_fingerprint=report.dataset_fingerprint,
        assertion_lexicon_version=report.assertion_lexicon_version,
        comparability_fingerprint=comparability_fingerprint(provenance),
        acceptance_fingerprint=acceptance_fingerprint(report.metric_configuration),
        metric_contract_snapshots=_contract_snapshots(report.metrics),
        metric_n=dict(report.summary.get("metric_n") or {}),
    )


def write_baseline(baseline: EvaluationBaseline, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(baseline.model_dump(mode="json"), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def load_baseline(path: Path) -> EvaluationBaseline:
    if not path.is_file():
        raise BaselineMismatchError(f"Baseline file not found: {path.name}")
    try:
        return EvaluationBaseline.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError, ValidationError) as exc:
        raise BaselineMismatchError("Baseline file is invalid.") from exc


def _contract_snapshots(metrics: dict[str, MetricValue]) -> dict[str, MetricContractSnapshot]:
    """Snapshot of every contract that governed a reported metric."""

    snapshots: dict[str, MetricContractSnapshot] = {}
    for name in metrics:
        contract = contract_for(name)
        if contract is None:
            continue
        snapshots[name] = MetricContractSnapshot(
            aggregation=contract.aggregation,
            direction=contract.direction,
            sample_size_unit=contract.sample_size_unit,
            unit_of_analysis=contract.unit_of_analysis,
            derived_from=list(contract.derived_from or ()),
            fingerprint=metric_contract_fingerprint(contract),
        )
    return snapshots


def compare_to_baseline(
    report: EvaluationRunReport,
    baseline: EvaluationBaseline,
    configuration: EvaluationConfiguration,
    *,
    retired_signatures: Sequence[str] = (),
) -> RegressionComparison:
    """Compare a candidate run to a baseline, only where they are comparable.

    Run-level identity mismatches raise :class:`BaselineMismatchError`: those
    runs are not two measurements of the same thing, so there is no paired
    comparison to make. Metric-level problems — an N/A, an unavailable metric,
    an insufficient sample, a changed contract — produce an ``incomparable``
    result carrying its typed reason.

    Model, prompt, corpus, embedding and reranker differences are the declared
    experiment and never block comparison; they are reported on
    ``comparability.experimental_differences``.
    """

    decision = assess_comparability(baseline_provenance(baseline), report_provenance(report))
    identity = [reason for reason in decision.reasons if reason in _IDENTITY_REASONS]
    if identity:
        raise BaselineMismatchError(_identity_message(identity), reason=identity[0])

    comparisons: list[MetricComparison] = []
    incomparable: list[MetricComparison] = []
    gating_regressed = False
    names = sorted(set(baseline.metrics) | set(report.metrics))
    for name in names:
        result = _compare_metric(name, report, baseline, configuration)
        if result.status == "incomparable":
            incomparable.append(result)
            continue
        comparisons.append(result)
        if result.gating_regression:
            gating_regressed = True

    failures = _compare_failures(report, baseline, retired_signatures)
    if failures.reintroduced or failures.introduced_gating:
        gating_regressed = True
    return RegressionComparison(
        baseline_id=baseline.baseline_id,
        dataset_version=baseline.dataset_version,
        comparability=decision,
        metrics=comparisons,
        incomparable_metrics=incomparable,
        incomparable=sorted(item.metric for item in incomparable),
        introduced_failures=failures.introduced,
        fixed_failures=failures.fixed,
        unchanged_failures=failures.unchanged,
        reintroduced_failures=failures.reintroduced,
        acceptance_changed=baseline.acceptance_fingerprint is not None
        and baseline.acceptance_fingerprint != acceptance_fingerprint(report.metric_configuration),
        gating_regressed=gating_regressed,
    )


def _identity_message(reasons: list[ComparabilityReason]) -> str:
    details = {
        ComparabilityReason.DATASET_MISMATCH: (
            "Dataset identity does not match the baseline. The two runs did not "
            "evaluate the same population."
        ),
        ComparabilityReason.EVALUATOR_VERSION_MISMATCH: (
            "Evaluator version does not match the baseline. Metric definitions " "may have changed."
        ),
        ComparabilityReason.MEASUREMENT_PROVENANCE_MISMATCH: (
            "Measurement provenance does not match the baseline (evaluation "
            "mode, ranking source, or measurement configuration)."
        ),
        ComparabilityReason.MISSING_PROVENANCE: (
            "Required provenance is missing from the baseline or the run. "
            "Compatibility cannot be established without it."
        ),
    }
    return " ".join(details[reason] for reason in reasons if reason in details)


def _compare_metric(
    name: str,
    report: EvaluationRunReport,
    baseline: EvaluationBaseline,
    configuration: EvaluationConfiguration,
) -> MetricComparison:
    contract = contract_for(name)
    if contract is None:
        raise EvaluationConfigurationError(
            f"Unknown metric '{name}'. No MetricContract exists for this "
            "metric, so its regression direction cannot be determined."
        )
    unit = contract.sample_size_unit
    candidate_n = _sample_size(report.summary.get("metric_n"), report.metrics, name)
    baseline_n = _sample_size(baseline.metric_n or None, baseline.metrics, name)
    recorded = baseline.metric_contract_snapshots.get(name)
    if recorded is not None:
        mismatch = recorded.mismatch_reason(contract)
        if mismatch is not None:
            return _incomparable(
                name, report, baseline, contract, candidate_n, baseline_n, unit, mismatch
            )
    if name not in baseline.metrics:
        return _incomparable(
            name,
            report,
            baseline,
            contract,
            candidate_n,
            baseline_n,
            unit,
            ComparabilityReason.UNAVAILABLE_BASELINE,
        )
    if name not in report.metrics:
        return _incomparable(
            name,
            report,
            baseline,
            contract,
            candidate_n,
            baseline_n,
            unit,
            ComparabilityReason.UNAVAILABLE_CANDIDATE,
        )
    previous = baseline.metrics[name]
    current = report.metrics[name]
    previous_na = not is_number(previous)
    current_na = not is_number(current)
    if previous_na and current_na:
        reason = ComparabilityReason.N_A_BOTH
    elif previous_na:
        reason = ComparabilityReason.N_A_BASELINE
    elif current_na:
        reason = ComparabilityReason.N_A_CANDIDATE
    else:
        reason = None
    if reason is not None:
        return _incomparable(
            name, report, baseline, contract, candidate_n, baseline_n, unit, reason
        )
    if contract.minimum_sample > 1:
        # Both sides matter: the result carries ``baseline_n`` and
        # ``candidate_n``, so which side was short is visible from the record.
        for _side, size in (("baseline", baseline_n), ("candidate", candidate_n)):
            if size is None:
                return _incomparable(
                    name,
                    report,
                    baseline,
                    contract,
                    candidate_n,
                    baseline_n,
                    unit,
                    ComparabilityReason.MISSING_PROVENANCE,
                )
            if size < contract.minimum_sample:
                return _incomparable(
                    name,
                    report,
                    baseline,
                    contract,
                    candidate_n,
                    baseline_n,
                    unit,
                    ComparabilityReason.INSUFFICIENT_SAMPLE,
                )

    delta = float(current) - float(previous)
    status = _status(delta, contract.direction)
    rule = configuration.threshold_for(name)
    # Both values passed ``is_number`` above (the n/a cases returned early).
    regressed = (
        _exceeds_regression(rule, cast(float, previous), cast(float, current))
        if rule is not None
        else False
    )
    return MetricComparison(
        metric=name,
        baseline=previous,
        current=current,
        delta=delta,
        status=status,
        direction=contract.direction,
        baseline_n=baseline_n,
        candidate_n=candidate_n,
        sample_size_unit=unit,
        gating_regression=bool(regressed and rule is not None and rule.required),
    )


def _incomparable(
    name: str,
    report: EvaluationRunReport,
    baseline: EvaluationBaseline,
    contract: MetricContract,
    candidate_n: int | None,
    baseline_n: int | None,
    unit: str,
    reason: ComparabilityReason,
) -> MetricComparison:
    return MetricComparison(
        metric=name,
        baseline=baseline.metrics.get(name, "n/a"),
        current=report.metrics.get(name, "n/a"),
        delta=None,
        status="incomparable",
        direction=contract.direction,
        baseline_n=baseline_n,
        candidate_n=candidate_n,
        sample_size_unit=unit,
        reason=reason.value,
    )


@dataclass(frozen=True, slots=True)
class _FailureResults:
    """Canonical set arithmetic over failure signatures. No winners, no ranking."""

    introduced: list[str]
    fixed: list[str]
    unchanged: list[str]
    reintroduced: list[str]
    introduced_gating: bool


def _compare_failures(
    report: EvaluationRunReport,
    baseline: EvaluationBaseline,
    retired_signatures: Sequence[str],
) -> _FailureResults:
    """Classify failures by canonical signature set.

    ``baseline = {A, B}``, ``candidate = {B, C}`` gives ``fixed = {A}``,
    ``unchanged = {B}``, ``introduced = {C}``. A retired signature that has come
    back is ``reintroduced``, never a brand-new failure, and it gates.
    """

    current = {failure_signature(item) for item in report.failures if not _is_run_level(item)}
    previous = set(baseline.failure_signatures)
    retired = set(retired_signatures)
    introduced = sorted(current - previous - retired)
    reintroduced = sorted(current & retired)
    fixed = sorted(previous - current)
    unchanged = sorted(current & previous)
    introduced_gating = any(
        item.gating and not _is_run_level(item) and failure_signature(item) in set(introduced)
        for item in report.failures
    )
    return _FailureResults(
        introduced=introduced,
        fixed=fixed,
        unchanged=unchanged,
        reintroduced=reintroduced,
        introduced_gating=introduced_gating,
    )


def _sample_size(
    sizes: dict[str, int] | None, metrics: dict[str, MetricValue], name: str
) -> int | None:
    """The ``n`` for a metric, whichever way the metric reports it.

    A row-averaged metric reports a contributing-row count; a micro rate has no
    rows of its own and reports its summed denominator instead. Either way the
    number must be the metric's actual unit, never a case count standing in for
    a claim count.
    """

    if isinstance(sizes, dict):
        value = sizes.get(name)
        if isinstance(value, int):
            return value
    denominator = denominator_of(name, metrics)
    return int(denominator) if is_number(denominator) else None


def failure_signature(failure: EvaluationFailure) -> str:
    """Canonical, stable identity for one measured failure.

    Deliberately free of timestamps, run ids, output paths and ordering: the
    same failure in two runs must produce the same string. Run-level threshold
    misses are not case failures and carry the reserved case id ``_run``; they
    are excluded so they cannot decay into "unchanged" case failures.
    """

    category = failure.failure_category.value if failure.failure_category else "none"
    stage = failure.likely_stage or ""
    return f"{failure.case_id}|{category}|{failure.metric}|{stage}"


def _is_run_level(failure: EvaluationFailure) -> bool:
    return failure.case_id == "_run"


def promote_failure(case: EvaluationCase, failure: EvaluationFailure) -> dict[str, object]:
    """Turn a measured failure into a permanent known-failure case."""

    if failure.failure_category is None:
        raise DatasetValidationError("Cannot promote a failure without a category.")
    slug = "".join(ch if ch.isalnum() else "-" for ch in failure.case_id.casefold()).strip("-")
    return {
        "case_id": f"kf-{slug}"[:80],
        "expected_failure": failure.failure_category.value,
        "case": case.model_dump(mode="json"),
    }


def load_known_failures(path: Path) -> KnownFailureFile:
    if not path.is_file():
        raise DatasetValidationError(f"Known-failure file not found: {path.name}")
    try:
        return KnownFailureFile.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError, ValidationError) as exc:
        raise DatasetValidationError("Known-failure file is invalid.") from exc


def verify_known_failures(
    known: KnownFailureFile,
    evaluators: list[Evaluator],
    *,
    k: int,
) -> list[EvaluationFailure]:
    """Each known failure must still be classified as its expected category.

    Detection is the pass condition. A miss is a gating harness failure.
    """

    misses: list[EvaluationFailure] = []
    for record in known.cases:
        found = False
        for evaluator in evaluators:
            if not evaluator.supports(record.case):
                continue
            for item in evaluator.evaluate(record.case, k=k):
                if item.failure_category == record.expected_failure and item.passed is False:
                    found = True
                    break
            if found:
                break
        if found:
            continue
        misses.append(
            EvaluationFailure(
                case_id=record.case_id,
                evaluator="known_failure",
                metric="known_failure_detection",
                value=0.0,
                failure_category=record.expected_failure,
                explanation=f"expected {record.expected_failure.value} was not detected",
                gating=True,
            )
        )
    return misses


def _status(delta: float, direction: MetricDirection) -> ComparisonStatus:
    if abs(delta) <= _EQUALITY_TOLERANCE:
        return "unchanged"
    # A count is a sample size, not a quality signal: a difference is a change,
    # never an improvement or a regression.
    if direction is MetricDirection.NOT_DIRECTIONAL:
        return "changed"
    improved = delta > 0 if direction is MetricDirection.HIGHER_IS_BETTER else delta < 0
    return "improved" if improved else "degraded"


def _exceeds_regression(rule: object, previous: float, current: float) -> bool:
    maximum: float | None = getattr(rule, "maximum_regression", None)
    direction = getattr(rule, "direction", None)
    if maximum is None or direction is None:
        return False
    if direction is MetricDirection.HIGHER_IS_BETTER:
        return previous - current > maximum + _EQUALITY_TOLERANCE
    return current - previous > maximum + _EQUALITY_TOLERANCE
