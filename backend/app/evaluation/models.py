"""Structured evaluation results. Artifacts store identifiers, not narratives."""

from __future__ import annotations

from typing import Any, Literal, TypeGuard

from pydantic import BaseModel, Field

from app.evaluation.taxonomy import FailureCategory

#: Metric state for a zero denominator. Never report 1.0 for nothing to evaluate.
NOT_APPLICABLE = "n/a"

#: A metric value is either a number or the ``NOT_APPLICABLE`` sentinel. Display
#: constants such as ``reliability.latency_definition`` are also strings and are
#: excluded from every numeric operation.
MetricValue = float | str


def is_number(value: object) -> TypeGuard[float]:
    """True when a metric value may participate in numeric aggregation."""

    return isinstance(value, int | float) and not isinstance(value, bool)


SafetyStatus = Literal["pass", "incomplete", "fail"]

#: One unit of evaluation evidence: which case, which evaluator, and the check
#: outcome it produced. This is the raw form every aggregate is built from.
EvaluationRow = tuple[str, str, "CheckOutcome"]


class CheckOutcome(BaseModel):
    """One metric observation produced by an evaluator."""

    metric: str
    value: MetricValue
    passed: bool | None = None
    failure_category: FailureCategory | None = None
    explanation: str = ""
    evidence_refs: list[str] = Field(default_factory=list)
    likely_stage: str | None = None
    gating: bool = False


class EvaluationFailure(BaseModel):
    case_id: str
    evaluator: str
    metric: str
    value: MetricValue
    failure_category: FailureCategory | None = None
    explanation: str
    evidence_refs: list[str] = Field(default_factory=list)
    likely_stage: str | None = None
    gating: bool = False


class EvaluationRunReport(BaseModel):
    """Machine-readable result of one evaluation run."""

    run_id: str
    created_at: str
    dataset: dict[str, str]
    model: dict[str, str]
    corpus_version: str
    embedding_model: str
    reranker_model: str
    prompt_versions: list[str]
    evaluator_version: str
    metric_configuration: dict[str, object]
    live_llm: bool
    ranking_source: str
    nondeterminism: str
    suites: list[str]
    metrics: dict[str, MetricValue]
    failures: list[EvaluationFailure]
    #: Free-form JSON sections written by the runner and read by the reports.
    summary: dict[str, Any]
    observations: list[dict[str, Any]]
    #: Content hash of the evaluation dataset. Optional so pre-Step-8 artifacts
    #: still parse; its absence makes a regression comparison incomparable
    #: rather than silently assuming two datasets with the same name and
    #: version are the same dataset.
    dataset_fingerprint: str | None = None
    #: Version of the deterministic assertion lexicon this run classified with.
    #: Optional so pre-fix artifacts still parse; recorded so a lexicon change
    #: is visible to regression comparability.
    assertion_lexicon_version: str | None = None
