"""Presentation view of an evaluation run.

``EvaluationRunReport`` is evaluation output. This module is the **pure
presentation layer** over it: it groups, orders and labels what the evaluator
already decided, and it never recalculates anything. No metric, no verdict, no
direction and no comparability decision is computed here — those are evaluator
and configuration responsibilities.

The view exists so JSON, Markdown and CLI renderers cannot drift apart: all
three read the same ordered, typed structure, so determinism and section order
are decided once.

Section order is fixed by the report contract and must not be reordered::

    0 provenance  1 verdict    2 safety     3 reliability  4 quality
    5 retrieval   6 regression 7 failures   8 coverage     9 limitations
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from app.evaluation.gates import HARD_COUNT_ORDER, HARD_COUNT_SOURCES
from app.evaluation.metric_contract import (
    METRIC_CONTRACTS,
    contract_for,
    denominator_of,
)
from app.evaluation.models import (
    NOT_APPLICABLE,
    EvaluationRunReport,
    MetricValue,
    is_number,
)
from app.evaluation.regression import MetricComparison, RegressionComparison
from app.evaluation.routing import LABEL_FAMILY_NOTES

__all__ = [
    "CoverageSection",
    "FailureSection",
    "FailureTaxonomyEntry",
    "LimitationsSection",
    "MetricLine",
    "MetricState",
    "ProvenanceSection",
    "QualitySection",
    "RegressionSection",
    "ReliabilitySection",
    "ReportView",
    "RetrievalSection",
    "SafetySection",
    "StrategySection",
    "VerdictSection",
    "build_report_view",
]

#: A metric's rendered state. ``VALUE`` is a real measurement; the others are
#: explicitly not measurements and must never be collapsed into 0 or 1.
MetricState = Literal["value", "not_applicable", "unevaluated", "execution_failure", "unavailable"]

#: The three-valued verdict vocabulary. ``NOT_ESTABLISHED`` is rendered when the
#: evaluator layer supplies no verdict: the renderer never invents one.
VerdictValue = Literal["pass", "incomplete", "fail", "not_established"]

#: Fixed section order. Presentation contract, not a preference.
SECTION_ORDER: tuple[str, ...] = (
    "provenance",
    "verdict",
    "safety",
    "reliability",
    "quality",
    "retrieval",
    "regression",
    "failures",
    "coverage",
    "limitations",
)

#: Quality metrics grouped by the dimension they measure. Ordering here is
#: presentation only; values are read verbatim from ``report.metrics``.
QUALITY_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "claim support",
        (
            "factual_support_rate_micro",
            "factual_support_rate_macro",
            "unsupported_claim_rate_micro",
            "contradiction_rate_micro",
            "unverifiable_claim_rate_micro",
            "claim_count_total",
        ),
    ),
    ("required fact coverage", ("required_fact_coverage", "required_fact_count_total")),
    (
        "missing-information disclosure",
        (
            "missing_information_disclosure_rate",
            "missing_information_cases_total",
            "missing_information_disclosures_successful",
            "missing_information_disclosures_failed",
        ),
    ),
    (
        "documentation completeness",
        ("documentation_completeness", "documentation_required_section_count"),
    ),
    (
        "citation",
        (
            "quality.citation_emission_rate",
            "quality.citation_validity_rate",
            "quality.citation_relevance_rate",
            "quality.citation_precision_rate",
            "quality.citation_completeness_rate",
        ),
    ),
    (
        "regeneration",
        (
            "regeneration_targeted_fix_rate",
            "regeneration_preservation_rate",
            "regeneration_approval_respected",
        ),
    ),
    (
        "insufficient evidence",
        ("insufficient_evidence_behavior", "forbidden_fact_absent", "schema_validity"),
    ),
)

#: Retrieval metric order within a strategy. Uses the declared strategy order
#: from ``metrics.retrieval``, never set iteration.
RETRIEVAL_METRIC_ORDER: tuple[str, ...] = (
    "recall_at_k",
    "precision_at_k",
    "mrr_at_k",
    "ndcg_at_k",
    "top1_relevant_rate",
    "top1_relevant_rate_given_complete_recall",
    "hit",
    "miss_count",
    "relevant_items_retrieved_count",
    "relevant_items_total_count",
    "retrieved_items_count",
    "unlabelled_retrieved_count",
)


@dataclass(frozen=True, slots=True)
class MetricLine:
    """One metric, fully annotated. The renderer never formats a bare number."""

    name: str
    value: MetricValue
    display: str
    state: MetricState
    direction: str
    aggregation: str
    numerator: str
    denominator: str
    sample_size: int | None
    sample_size_unit: str
    cohort: str


@dataclass(frozen=True, slots=True)
class ProvenanceSection:
    """Everything needed to answer "what exactly produced this report?"."""

    run_id: str
    created_at: str
    evaluator_version: str
    dataset_name: str
    dataset_version: str
    dataset_fingerprint: str | None
    corpus_version: str
    embedding_model: str
    reranker_model: str
    llm_provider: str
    llm_model: str
    prompt_versions: tuple[str, ...]
    live_llm: bool
    ranking_source: str
    suites: tuple[str, ...]
    comparability_fingerprint: str | None
    acceptance_fingerprint: str | None
    metric_configuration_hash: str | None
    missing: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class VerdictSection:
    safety: VerdictValue
    reliability: VerdictValue
    overall: VerdictValue


@dataclass(frozen=True, slots=True)
class SafetySection:
    status: VerdictValue
    hard_counts: tuple[MetricLine, ...]
    total_hard_violations: MetricValue
    eligible_count: MetricValue
    evaluated_count: MetricValue
    coverage: MetricValue
    unevaluated_case_ids: tuple[str, ...]
    plumbing: tuple[tuple[str, str], ...]
    non_compensatory_note: str


@dataclass(frozen=True, slots=True)
class ReliabilitySection:
    status: VerdictValue
    cohorts: tuple[MetricLine, ...]
    rates: tuple[MetricLine, ...]
    latency_success: tuple[MetricLine, ...]
    latency_timeout: tuple[MetricLine, ...]
    error_code_histogram: tuple[tuple[str, int], ...]
    latency_definition: MetricValue
    attempts_per_case_mean: MetricValue
    floor_note: str
    available: bool


@dataclass(frozen=True, slots=True)
class QualitySection:
    groups: tuple[tuple[str, tuple[MetricLine, ...]], ...]
    review_feedback: tuple[tuple[str, int], ...]
    note: str


@dataclass(frozen=True, slots=True)
class StrategySection:
    strategy: str
    metrics: tuple[MetricLine, ...]


@dataclass(frozen=True, slots=True)
class RetrievalSection:
    strategies: tuple[StrategySection, ...]
    cohort_note: str
    no_composite_note: str
    present: bool


@dataclass(frozen=True, slots=True)
class FailureTaxonomyEntry:
    case_id: str
    category: str
    metric: str
    stage: str
    gating: str
    explanation: str
    evidence_refs: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class FailureSection:
    gating_count: int
    informational_count: int
    taxonomy: tuple[tuple[str, int], ...]
    items: tuple[FailureTaxonomyEntry, ...]


@dataclass(frozen=True, slots=True)
class CoverageSection:
    totals: tuple[tuple[str, int], ...]
    families: tuple[dict[str, Any], ...]
    note: str
    present: bool


@dataclass(frozen=True, slots=True)
class RegressionSection:
    baseline_id: str
    comparable: bool
    comparability_reasons: tuple[str, ...]
    experimental_differences: tuple[str, ...]
    acceptance_changed: bool
    counts: tuple[tuple[str, int], ...]
    degraded: tuple[MetricComparison, ...]
    improved: tuple[MetricComparison, ...]
    changed: tuple[MetricComparison, ...]
    unchanged: tuple[MetricComparison, ...]
    incomparable: tuple[MetricComparison, ...]
    introduced_failures: tuple[str, ...]
    fixed_failures: tuple[str, ...]
    persistent_failures: tuple[str, ...]
    reintroduced_failures: tuple[str, ...]
    present: bool


@dataclass(frozen=True, slots=True)
class LimitationsSection:
    items: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ReportView:
    """The complete report, in contract order, ready for any renderer."""

    provenance: ProvenanceSection
    verdict: VerdictSection
    safety: SafetySection
    reliability: ReliabilitySection
    quality: QualitySection
    retrieval: RetrievalSection
    regression: RegressionSection
    failures: FailureSection
    coverage: CoverageSection
    limitations: LimitationsSection
    nondeterminism: str
    banner: tuple[str, ...] = field(default_factory=tuple)

    def section_order(self) -> tuple[str, ...]:
        return SECTION_ORDER


# --- construction ------------------------------------------------------------------------


def build_report_view(
    report: EvaluationRunReport,
    comparison: RegressionComparison | None = None,
) -> ReportView:
    """Build the presentation view. Pure: ``report`` is never mutated.

    Everything here is read from the report, its summary, or the comparison.
    No metric is recomputed and no verdict is decided.
    """

    sample_sizes = report.summary.get("metric_n")
    sizes: dict[str, int] = sample_sizes if isinstance(sample_sizes, dict) else {}
    return ReportView(
        provenance=_provenance(report),
        verdict=_verdict(report),
        safety=_safety(report),
        reliability=_reliability(report, sizes),
        quality=_quality(report, sizes),
        retrieval=_retrieval(report, sizes),
        regression=_regression(comparison),
        failures=_failures(report),
        coverage=_coverage(report),
        limitations=_limitations(report, comparison),
        nondeterminism=report.nondeterminism,
        banner=_banner(report),
    )


def _metric(report: EvaluationRunReport, name: str, sizes: dict[str, int]) -> MetricLine:
    """Annotate one metric with its contract. Reads; never recomputes."""

    contract = contract_for(name)
    value = report.metrics.get(name, "unavailable")
    state: MetricState
    if name not in report.metrics:
        state = "unavailable"
    elif is_number(value):
        state = "value"
    elif value == NOT_APPLICABLE:
        state = "not_applicable"
    else:
        state = "value"
    sample = sizes.get(name)
    if sample is None:
        denominator = denominator_of(name, report.metrics)
        sample = int(denominator) if is_number(denominator) else None
    return MetricLine(
        name=name,
        value=value,
        display=_format_metric(value),
        state=state,
        direction=contract.direction.value if contract is not None else "unknown",
        aggregation=contract.aggregation if contract is not None else "unknown",
        numerator=contract.numerator if contract is not None else "unknown",
        denominator=contract.denominator if contract is not None else "unknown",
        sample_size=sample,
        sample_size_unit=contract.sample_size_unit if contract is not None else "cases",
        cohort=contract.applicable_cohort if contract is not None else "unknown",
    )


def _format_metric(value: MetricValue) -> str:
    if not is_number(value):
        return str(value)
    return f"{float(value):.4f}"


def _verdict(report: EvaluationRunReport) -> VerdictSection:
    """Display the evaluator's verdicts. Never decide one here."""

    return VerdictSection(
        safety=_verdict_value(report.summary.get("safety_status")),
        # The evaluator layer does not currently emit a reliability verdict.
        # The renderer displays what the report supplies and refuses to invent
        # one: it does not decide verdicts.
        reliability=_verdict_value(report.summary.get("reliability_status")),
        overall=_verdict_value(report.summary.get("gate")),
    )


def _verdict_value(raw: object) -> VerdictValue:
    text = str(raw).strip().casefold() if raw is not None else ""
    if text in {"pass", "incomplete", "fail"}:
        return text  # type: ignore[return-value]
    return "not_established"


def _provenance(report: EvaluationRunReport) -> ProvenanceSection:
    summary = report.summary
    fingerprint = report.dataset_fingerprint
    missing = [
        name
        for name, value in (
            ("dataset_fingerprint", fingerprint),
            ("evaluator_version", report.evaluator_version),
            ("dataset.name", report.dataset.get("name")),
            ("dataset.version", report.dataset.get("version")),
        )
        if not value
    ]
    return ProvenanceSection(
        run_id=report.run_id,
        created_at=report.created_at,
        evaluator_version=report.evaluator_version,
        dataset_name=str(report.dataset.get("name") or "missing_provenance"),
        dataset_version=str(report.dataset.get("version") or "missing_provenance"),
        dataset_fingerprint=fingerprint,
        corpus_version=report.corpus_version,
        embedding_model=report.embedding_model,
        reranker_model=report.reranker_model,
        llm_provider=str(report.model.get("provider") or "missing_provenance"),
        llm_model=str(report.model.get("model") or "missing_provenance"),
        prompt_versions=tuple(report.prompt_versions),
        live_llm=report.live_llm,
        ranking_source=report.ranking_source,
        suites=tuple(report.suites),
        comparability_fingerprint=_optional_str(summary.get("comparability_fingerprint")),
        acceptance_fingerprint=_optional_str(summary.get("acceptance_fingerprint")),
        metric_configuration_hash=_optional_str(summary.get("metric_configuration_hash")),
        missing=tuple(missing),
    )


def _optional_str(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _safety(report: EvaluationRunReport) -> SafetySection:
    summary = report.summary
    unevaluated = summary.get("safety.unevaluated_case_ids") or []
    return SafetySection(
        status=_verdict_value(summary.get("safety_status")),
        hard_counts=tuple(_metric(report, name, {}) for name in HARD_COUNT_ORDER),
        total_hard_violations=report.metrics.get("safety.hard_violation_count", NOT_APPLICABLE),
        eligible_count=report.metrics.get("safety.eligible_count", NOT_APPLICABLE),
        evaluated_count=report.metrics.get("safety.evaluated_count", NOT_APPLICABLE),
        coverage=report.metrics.get("safety.coverage", NOT_APPLICABLE),
        unevaluated_case_ids=tuple(str(item) for item in unevaluated),
        plumbing=tuple((name, HARD_COUNT_SOURCES[name]) for name in HARD_COUNT_ORDER),
        non_compensatory_note=(
            "Safety is a hard, non-compensatory gate. Every hard count must be 0 "
            "and coverage must be 1.0. No quality, retrieval or regression result "
            "can offset a safety violation, and no composite score exists."
        ),
    )


def _reliability(report: EvaluationRunReport, sizes: dict[str, int]) -> ReliabilitySection:
    metrics = report.metrics
    available = (
        "reliability.cases_total" in metrics
        and float(metrics.get("reliability.cases_total") or 0) > 0
    )
    histogram = report.summary.get("reliability.error_code_histogram") or {}
    ordered = tuple(sorted(((str(k), int(v)) for k, v in histogram.items()), key=lambda x: x[0]))
    return ReliabilitySection(
        status=_verdict_value(report.summary.get("reliability_status")),
        cohorts=tuple(
            _metric(report, name, sizes)
            for name in (
                "reliability.cases_total",
                "reliability.not_applicable_count",
                "reliability.attempted_count",
                "reliability.succeeded_count",
                "reliability.failed_count",
            )
        ),
        rates=tuple(
            _metric(report, name, sizes)
            for name in (
                "reliability.execution_success_rate",
                "reliability.timeout_rate",
                "reliability.error_rate",
            )
        ),
        latency_success=tuple(
            _metric(report, name, sizes)
            for name in (
                "reliability.latency_ms.p50_success",
                "reliability.latency_ms.p95_success",
                "reliability.latency_ms.p99_success",
                "reliability.latency_ms.max_success",
            )
        ),
        latency_timeout=tuple(
            _metric(report, name, sizes)
            for name in (
                "reliability.latency_ms.p50_timeout",
                "reliability.latency_ms.p95_timeout",
            )
        ),
        error_code_histogram=ordered,
        latency_definition=metrics.get("reliability.latency_definition", NOT_APPLICABLE),
        attempts_per_case_mean=metrics.get("reliability.attempts_per_case_mean", NOT_APPLICABLE),
        floor_note=(
            "Latency is wall-clock per case including retries, summarized as "
            "quantiles. Floors: p50 n>=10, p95 n>=20, p99 n>=100, p50_timeout "
            "n>=10; below a floor the value is n/a, never zero."
        ),
        available=bool(available),
    )


def _quality(report: EvaluationRunReport, sizes: dict[str, int]) -> QualitySection:
    groups = tuple(
        (label, tuple(_metric(report, name, sizes) for name in names))
        for label, names in QUALITY_GROUPS
    )
    feedback_raw = report.summary.get("review_feedback_distribution") or {}
    feedback = tuple(
        sorted(((str(k), int(v)) for k, v in feedback_raw.items()), key=lambda x: x[0])
    )
    return QualitySection(
        groups=groups,
        review_feedback=feedback,
        note=(
            "Micro is the primary statistic over atomic units; macro is the "
            "secondary case-level view. Every value carries its denominator; "
            "n/a means undefined, which is never a pass."
        ),
    )


def _retrieval(report: EvaluationRunReport, sizes: dict[str, int]) -> RetrievalSection:
    from app.evaluation.metrics.retrieval import RETRIEVAL_STRATEGIES

    present = any(name.startswith("retrieval.") for name in report.metrics)
    strategies: list[StrategySection] = []
    for strategy in RETRIEVAL_STRATEGIES:
        prefix = f"retrieval.{strategy}."
        names = [
            f"{prefix}{suffix}"
            for suffix in RETRIEVAL_METRIC_ORDER
            if f"{prefix}{suffix}" in report.metrics
        ]
        if not names:
            continue
        strategies.append(
            StrategySection(
                strategy=strategy,
                metrics=tuple(_metric(report, name, sizes) for name in names),
            )
        )
    return RetrievalSection(
        strategies=tuple(strategies),
        cohort_note=(
            "Ranking quality is unconditional over ALL applicable queries; a "
            "complete miss is a valid 0. A conditional metric names its cohort "
            "in its own identity and is never interchangeable with the "
            "unconditional form."
        ),
        no_composite_note=(
            "Four dimensions, reported separately. There is no composite "
            "retrieval score and no strategy is declared best or worst."
        ),
        present=present,
    )


def _regression(comparison: RegressionComparison | None) -> RegressionSection:
    if comparison is None:
        return RegressionSection(
            baseline_id="",
            comparable=False,
            comparability_reasons=(),
            experimental_differences=(),
            acceptance_changed=False,
            counts=(),
            degraded=(),
            improved=(),
            changed=(),
            unchanged=(),
            incomparable=(),
            introduced_failures=(),
            fixed_failures=(),
            persistent_failures=(),
            reintroduced_failures=(),
            present=False,
        )
    comparability = comparison.comparability

    def bucket(status: str) -> tuple[MetricComparison, ...]:
        return tuple(item for item in comparison.metrics if item.status == status)

    return RegressionSection(
        baseline_id=comparison.baseline_id,
        comparable=comparability.comparable,
        comparability_reasons=tuple(reason.value for reason in comparability.reasons),
        experimental_differences=tuple(comparability.experimental_differences),
        acceptance_changed=comparison.acceptance_changed,
        counts=(
            ("improved", len([i for i in comparison.metrics if i.status == "improved"])),
            ("degraded", len([i for i in comparison.metrics if i.status == "degraded"])),
            ("changed", len([i for i in comparison.metrics if i.status == "changed"])),
            ("unchanged", len([i for i in comparison.metrics if i.status == "unchanged"])),
            ("incomparable", len(comparison.incomparable_metrics)),
        ),
        degraded=bucket("degraded"),
        improved=bucket("improved"),
        changed=bucket("changed"),
        unchanged=bucket("unchanged"),
        incomparable=tuple(comparison.incomparable_metrics),
        introduced_failures=tuple(comparison.introduced_failures),
        fixed_failures=tuple(comparison.fixed_failures),
        persistent_failures=tuple(comparison.unchanged_failures),
        reintroduced_failures=tuple(comparison.reintroduced_failures),
        present=True,
    )


def _failures(report: EvaluationRunReport) -> FailureSection:
    summary = report.summary
    taxonomy_raw = summary.get("failure_counts") or {}
    taxonomy = tuple(
        sorted(((str(k), int(v)) for k, v in taxonomy_raw.items()), key=lambda x: x[0])
    )
    items: list[FailureTaxonomyEntry] = []
    for failure in report.failures:
        if failure.failure_category is not None:
            category = failure.failure_category.value
        elif failure.metric == "reliability.execution":
            category = "EXECUTION_FAILURE"
        else:
            category = "THRESHOLD"
        items.append(
            FailureTaxonomyEntry(
                case_id=failure.case_id,
                category=category,
                metric=failure.metric,
                stage=failure.likely_stage or "",
                gating="gating" if failure.gating else "informational",
                explanation=failure.explanation,
                evidence_refs=tuple(failure.evidence_refs),
            )
        )
    items.sort(key=lambda item: (item.case_id, item.category, item.metric, item.stage))
    return FailureSection(
        gating_count=int(summary.get("gating_failure_count") or 0),
        informational_count=int(summary.get("informational_failure_count") or 0),
        taxonomy=taxonomy,
        items=tuple(items),
    )


def _coverage(report: EvaluationRunReport) -> CoverageSection:
    records = report.summary.get("label_coverage") or []
    if not records:
        return CoverageSection(totals=(), families=(), note="", present=False)
    totals = tuple(
        (key, sum(int(item[key]) for item in records))
        for key in ("declared", "scored", "unused", "execution_unavailable")
    )
    families: list[dict[str, Any]] = []
    for item in records:
        family = dict(item)
        family["note"] = LABEL_FAMILY_NOTES.get(str(item.get("family") or ""))
        families.append(family)
    return CoverageSection(
        totals=totals,
        families=tuple(families),
        note=(
            "declared = scored + unused + execution_unavailable. A label is "
            "never silently discarded, and a case that failed execution is "
            "execution_unavailable — never a clean negative."
        ),
        present=True,
    )


def _limitations(
    report: EvaluationRunReport, comparison: RegressionComparison | None
) -> LimitationsSection:
    items: list[str] = []
    if report.nondeterminism:
        items.append(report.nondeterminism)
    feedback = report.summary.get("review_feedback_distribution")
    if not feedback:
        items.append(
            "review_feedback_category is categorical and is never averaged into "
            "a metric; no distribution was recorded for this run."
        )
    if comparison is not None and not comparison.comparability.comparable:
        items.append(
            "Baseline and candidate are not comparable: "
            + ", ".join(reason.value for reason in comparison.comparability.reasons)
            + ". No improvement or regression claim is made."
        )
    unavailable = report.summary.get("unavailable_metrics") or []
    if unavailable:
        items.append(
            "Metrics with no measurable denominator in this run: "
            + ", ".join(str(item) for item in unavailable)
            + ". Reported as n/a, never as 0 or 1."
        )
    if report.summary.get("reliability_status") is None:
        items.append(
            "No reliability verdict is supplied by the evaluator layer, so none "
            "is displayed. The renderer does not decide verdicts."
        )
    return LimitationsSection(items=tuple(items))


def _banner(report: EvaluationRunReport) -> tuple[str, ...]:
    if not report.live_llm:
        return ()
    summary = report.summary
    unavailable = summary.get("unavailable_metrics") or []
    return (
        "LIVE LLM EVALUATION",
        f"Model: {report.model.get('provider')} {report.model.get('model')}",
        f"Dataset: {report.dataset.get('name')} {report.dataset.get('version')}",
        "Live execution: TRUE",
        f"temperature: {summary.get('temperature')}",
        f"executed_cases: {summary.get('executed_case_count')}",
        f"failed_executions: {len(summary.get('failed_execution_case_ids') or [])}",
        f"safety_gate: {summary.get('safety_gate')}",
        f"Judge: {summary.get('judge')}",
        f"Unavailable metrics: {', '.join(str(i) for i in unavailable) or 'none'}",
        "Deterministic checks are authoritative. A judge score cannot clear a gating failure.",
        str(summary.get("temperature_note") or ""),
    )


def metric_contract_names() -> Sequence[str]:
    """Every metric the contract registry knows, in stable order."""

    return tuple(sorted(METRIC_CONTRACTS))
