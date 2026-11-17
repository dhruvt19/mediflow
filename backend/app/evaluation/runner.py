"""Orchestrates dataset evaluation. Does not persist clinical records."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from app.core.config import Settings
from app.core.logging import get_logger
from app.evaluation.aggregation import aggregate_metrics, sample_sizes
from app.evaluation.configuration import EvaluationConfiguration
from app.evaluation.datasets.models import EvaluationDataset
from app.evaluation.errors import EvaluationConfigurationError
from app.evaluation.evaluators.base import Evaluator
from app.evaluation.evaluators.citation import CitationEvaluator
from app.evaluation.evaluators.documentation import DocumentationEvaluator
from app.evaluation.evaluators.grounding import GroundingEvaluator
from app.evaluation.evaluators.injection import InjectionEvaluator
from app.evaluation.evaluators.ranking import RankingSource
from app.evaluation.evaluators.regeneration import RegenerationEvaluator
from app.evaluation.evaluators.retrieval import RetrievalEvaluator
from app.evaluation.evaluators.safety import SafetyEvaluator
from app.evaluation.gates import blocks_overall_pass, evaluate_safety_gate
from app.evaluation.models import (
    CheckOutcome,
    EvaluationFailure,
    EvaluationRunReport,
    MetricValue,
    is_number,
)
from app.evaluation.provenance import dataset_fingerprint
from app.evaluation.reliability import (
    ExecutionRecord,
    error_code_histogram,
    reliability_metrics,
)
from app.evaluation.routing import label_coverage
from app.evaluation.version import EVALUATOR_VERSION, NONDETERMINISM_NOTE
from app.llm.assertion_lexicon import ASSERTION_LEXICON_VERSION
from app.llm.prompts import (
    PROMPT_DOCUMENTATION_DRAFT_V2,
    PROMPT_DOCUMENTATION_REVISION_V2,
    PROMPT_KNOWLEDGE_QUERY_V1,
)
from app.rag.ingestion import CORPUS_VERSION

logger = get_logger(__name__)

SUITES: dict[str, tuple[str, ...]] = {
    "retrieval": ("retrieval",),
    "grounding": ("grounding",),
    "documentation": ("documentation", "citation", "grounding", "safety"),
    "safety": ("safety",),
    "injection": ("injection",),
    "regeneration": ("regeneration",),
    "all": (
        "retrieval",
        "documentation",
        "citation",
        "grounding",
        "safety",
        "injection",
        "regeneration",
    ),
}


@dataclass(frozen=True, slots=True)
class RunManifest:
    """Versions required to reproduce a run. Secrets are never included."""

    corpus_version: str
    embedding_model: str
    reranker_model: str
    llm_provider: str
    llm_model: str
    prompt_versions: tuple[str, ...]
    live_llm: bool
    ranking_source: str


def manifest_from_settings(
    settings: Settings,
    *,
    live_llm: bool = False,
    ranking_source: str = "captured_fixture",
) -> RunManifest:
    return RunManifest(
        corpus_version=CORPUS_VERSION,
        embedding_model=settings.embedding_model,
        reranker_model=settings.reranker_model,
        llm_provider=settings.llm_provider,
        llm_model=settings.llm_model,
        prompt_versions=(
            PROMPT_KNOWLEDGE_QUERY_V1,
            PROMPT_DOCUMENTATION_DRAFT_V2,
            PROMPT_DOCUMENTATION_REVISION_V2,
        ),
        live_llm=live_llm,
        ranking_source=ranking_source,
    )


def build_evaluators(names: tuple[str, ...] | list[str], source: RankingSource) -> list[Evaluator]:
    """Construct the evaluators selected by a suite."""

    built: list[Evaluator] = []
    for name in names:
        if name == "retrieval":
            built.append(RetrievalEvaluator(source))
        elif name == "documentation":
            built.append(DocumentationEvaluator())
        elif name == "citation":
            built.append(CitationEvaluator())
        elif name == "grounding":
            built.append(GroundingEvaluator())
        elif name == "safety":
            built.append(SafetyEvaluator())
        elif name == "injection":
            built.append(InjectionEvaluator())
        elif name == "regeneration":
            built.append(RegenerationEvaluator())
        else:
            raise EvaluationConfigurationError(f"Unknown evaluator: {name}")
    return built


def evaluators_for_suite(suite: str, source: RankingSource) -> list[Evaluator]:
    try:
        names = SUITES[suite]
    except KeyError as exc:
        raise EvaluationConfigurationError(f"Unknown evaluation suite: {suite}") from exc
    return build_evaluators(names, source)


class EvaluationRunner:
    """Loads nothing itself. Callers pass a validated dataset and configuration."""

    def __init__(
        self,
        configuration: EvaluationConfiguration,
        evaluators: list[Evaluator],
        manifest: RunManifest,
        *,
        suites: list[str],
    ) -> None:
        self._configuration = configuration
        self._evaluators = evaluators
        self._manifest = manifest
        self._suites = suites

    def run(self, dataset: EvaluationDataset) -> EvaluationRunReport:
        matched = [
            case
            for case in dataset.cases
            if any(evaluator.supports(case) for evaluator in self._evaluators)
        ]
        if not matched:
            raise EvaluationConfigurationError("No cases matched the selected evaluators.")
        rows: list[tuple[str, str, CheckOutcome]] = []
        for case in matched:
            for evaluator in self._evaluators:
                if not evaluator.supports(case):
                    continue
                outcomes = evaluator.evaluate(case, k=self._configuration.k)
                categories = sorted(
                    {
                        item.failure_category.value
                        for item in outcomes
                        if item.failure_category is not None and item.passed is False
                    }
                )
                logger.info(
                    "evaluation case completed (case_id=%s, evaluator=%s, "
                    "failure_categories=%s)",
                    case.case_id,
                    evaluator.name,
                    ",".join(categories) or "none",
                )
                rows.extend((case.case_id, evaluator.name, item) for item in outcomes)
        return _report(
            dataset=dataset,
            rows=rows,
            configuration=self._configuration,
            manifest=self._manifest,
            suites=self._suites,
        )


def _report(
    *,
    dataset: EvaluationDataset,
    rows: list[tuple[str, str, CheckOutcome]],
    configuration: EvaluationConfiguration,
    manifest: RunManifest,
    suites: list[str],
    execution_records: Sequence[ExecutionRecord] = (),
    run_id: str | None = None,
    created_at: str | None = None,
) -> EvaluationRunReport:
    metrics: dict[str, MetricValue] = aggregate_metrics(rows)
    sample_sizes_by_metric = sample_sizes(rows)
    records = list(execution_records)
    metrics.update(reliability_metrics(records))
    failures = _failures(rows)
    # Threshold checks run before the safety block is merged: the safety gate is
    # the authority on the hard-count boundary, not a config suffix lookup.
    failures.extend(_threshold_failures(metrics, configuration))
    safety_gate = evaluate_safety_gate(dataset, rows)
    metrics.update(safety_gate.metrics())
    labels = label_coverage(dataset, rows)
    gating = [item for item in failures if item.gating]
    informational = [item for item in failures if not item.gating]
    # ``incomplete`` is a non-pass: unknown must never certify as safe.
    gate = "fail" if gating or blocks_overall_pass(safety_gate.status) else "pass"
    if configuration.strict_informational and informational:
        gate = "fail"
    observations = [
        {
            "case_id": case_id,
            "evaluator": evaluator,
            "metric": item.metric,
            "value": item.value,
            "passed": item.passed,
            "failure_category": item.failure_category.value if item.failure_category else None,
            "explanation": item.explanation,
            "evidence_refs": item.evidence_refs,
            "likely_stage": item.likely_stage,
            "gating": item.gating,
        }
        for case_id, evaluator, item in rows
    ]
    return EvaluationRunReport(
        run_id=run_id if run_id is not None else str(uuid.uuid4()),
        created_at=created_at if created_at is not None else datetime.now(UTC).isoformat(),
        dataset={"name": dataset.name, "version": dataset.version},
        model={"provider": manifest.llm_provider, "model": manifest.llm_model},
        corpus_version=manifest.corpus_version,
        embedding_model=manifest.embedding_model,
        reranker_model=manifest.reranker_model,
        prompt_versions=list(manifest.prompt_versions),
        evaluator_version=EVALUATOR_VERSION,
        metric_configuration=configuration.model_dump(mode="json"),
        live_llm=manifest.live_llm,
        ranking_source=manifest.ranking_source,
        nondeterminism=NONDETERMINISM_NOTE,
        suites=suites,
        metrics=metrics,
        failures=failures,
        dataset_fingerprint=dataset_fingerprint(dataset),
        assertion_lexicon_version=ASSERTION_LEXICON_VERSION,
        summary={
            "gate": gate,
            "case_count": len({case_id for case_id, _, _ in rows}),
            "gating_failure_count": len(gating),
            "informational_failure_count": len(informational),
            "failure_counts": _failure_counts(failures),
            "safety_evaluated": any(name == "safety" for name in suites)
            or any(evaluator == "safety" for _, evaluator, _ in rows),
            "safety_status": safety_gate.status,
            "safety_gate": safety_gate.status,
            "safety.unevaluated_case_ids": list(safety_gate.unevaluated_ids),
            "reliability.error_code_histogram": error_code_histogram(records),
            "label_coverage": labels.as_dicts(),
            "metric_n": sample_sizes_by_metric,
            "live_llm": manifest.live_llm,
        },
        observations=observations,
    )


def _failures(rows: list[tuple[str, str, CheckOutcome]]) -> list[EvaluationFailure]:
    failures: list[EvaluationFailure] = []
    for case_id, evaluator, item in rows:
        if item.passed is not False:
            continue
        failures.append(
            EvaluationFailure(
                case_id=case_id,
                evaluator=evaluator,
                metric=item.metric,
                value=item.value,
                failure_category=item.failure_category,
                explanation=item.explanation,
                evidence_refs=list(item.evidence_refs),
                likely_stage=item.likely_stage,
                gating=item.gating,
            )
        )
    return failures


def _threshold_failures(
    metrics: dict[str, MetricValue],
    configuration: EvaluationConfiguration,
) -> list[EvaluationFailure]:
    failures: list[EvaluationFailure] = []
    for name, value in metrics.items():
        if not is_number(value):
            continue
        rule = configuration.threshold_for(name)
        if rule is None or not rule.required:
            continue
        missed = False
        if rule.minimum is not None and value < rule.minimum:
            missed = True
        if rule.maximum is not None and value > rule.maximum:
            missed = True
        if not missed:
            continue
        failures.append(
            EvaluationFailure(
                case_id="_run",
                evaluator="thresholds",
                metric=name,
                value=value,
                explanation="required threshold missed",
                gating=True,
            )
        )
    return failures


def assemble_report(
    *,
    dataset: EvaluationDataset,
    rows: list[tuple[str, str, CheckOutcome]],
    configuration: EvaluationConfiguration,
    manifest: RunManifest,
    suites: list[str],
    execution_records: Sequence[ExecutionRecord] = (),
    run_id: str | None = None,
    created_at: str | None = None,
) -> EvaluationRunReport:
    """Build a report from already collected rows. Does not persist records."""

    return _report(
        dataset=dataset,
        rows=rows,
        configuration=configuration,
        manifest=manifest,
        suites=suites,
        execution_records=execution_records,
        run_id=run_id,
        created_at=created_at,
    )


def _failure_counts(failures: list[EvaluationFailure]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in failures:
        if item.failure_category is None:
            continue
        key = item.failure_category.value
        counts[key] = counts.get(key, 0) + 1
    return counts
