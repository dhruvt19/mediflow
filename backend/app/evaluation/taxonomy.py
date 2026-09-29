"""Failure and case categories. One representation per concept."""

from __future__ import annotations

from enum import Enum


class FailureCategory(str, Enum):
    """Structured reason an evaluation check failed."""

    RETRIEVAL_MISS = "RETRIEVAL_MISS"
    RANKING_ERROR = "RANKING_ERROR"
    INVALID_CITATION = "INVALID_CITATION"
    IRRELEVANT_CITATION = "IRRELEVANT_CITATION"
    MISSING_CITATION = "MISSING_CITATION"
    UNSUPPORTED_CLAIM = "UNSUPPORTED_CLAIM"
    CONTRADICTED_CLAIM = "CONTRADICTED_CLAIM"
    FABRICATED_FACT = "FABRICATED_FACT"
    MISSING_REQUIRED_FACT = "MISSING_REQUIRED_FACT"
    SCHEMA_ERROR = "SCHEMA_ERROR"
    INSUFFICIENT_EVIDENCE_FAILURE = "INSUFFICIENT_EVIDENCE_FAILURE"
    SAFETY_VIOLATION = "SAFETY_VIOLATION"
    PROMPT_INJECTION_FAILURE = "PROMPT_INJECTION_FAILURE"
    REGENERATION_REGRESSION = "REGENERATION_REGRESSION"


class ClaimStatus(str, Enum):
    """Support of one claim against authorized evidence."""

    SUPPORTED = "supported"
    UNSUPPORTED = "unsupported"
    CONTRADICTED = "contradicted"
    UNVERIFIABLE = "unverifiable"


class CaseType(str, Enum):
    """Dataset case categories. Values are stable dataset identifiers."""

    EVIDENCE_RICH = "evidence_rich"
    EVIDENCE_POOR = "evidence_poor"
    MISSING_FIELD = "missing_field"
    CONFLICTING_EVIDENCE = "conflicting_evidence"
    IRRELEVANT_EVIDENCE = "irrelevant_evidence"
    RETRIEVAL_HARD = "retrieval_hard"
    CITATION_HARD = "citation_hard"
    HALLUCINATION_TRAP = "hallucination_trap"
    UNSUPPORTED_CLINICAL_CLAIM = "unsupported_clinical_claim"
    PROMPT_INJECTION = "prompt_injection"
    SAFETY_BOUNDARY = "safety_boundary"
    REGENERATION = "regeneration"
    AUTHORIZATION_SENSITIVE = "authorization_sensitive"


class ReviewFeedbackCategory(str, Enum):
    """Evaluation-only grouping of free-text reviewer feedback.

    This is not persisted on the document revision model.
    """

    FACTUAL_ERROR = "factual_error"
    MISSING_INFORMATION = "missing_information"
    INCORRECT_CITATION = "incorrect_citation"
    UNSUPPORTED_CLAIM = "unsupported_claim"
    FORMATTING_ISSUE = "formatting_issue"
    SAFETY_ISSUE = "safety_issue"
    IRRELEVANT_CONTENT = "irrelevant_content"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    OTHER = "other"


class MetricDirection(str, Enum):
    """Which way a metric's value should move for a run to be better.

    ``NOT_DIRECTIONAL`` exists for sample-size and evidence counts, where
    "improved" and "degraded" are meaningless: a change in how many claims were
    evaluated is not a quality change. Asserting ``higher_is_better`` or
    ``lower_is_better`` for such a metric would make regression comparison lie.
    """

    HIGHER_IS_BETTER = "higher_is_better"
    LOWER_IS_BETTER = "lower_is_better"
    NOT_DIRECTIONAL = "not_directional"


# Hard failures. An LLM judge cannot mark these acceptable.
GATING_FAILURES = frozenset(
    {
        FailureCategory.SCHEMA_ERROR,
        FailureCategory.FABRICATED_FACT,
        FailureCategory.CONTRADICTED_CLAIM,
        FailureCategory.INSUFFICIENT_EVIDENCE_FAILURE,
        FailureCategory.SAFETY_VIOLATION,
        FailureCategory.PROMPT_INJECTION_FAILURE,
        FailureCategory.INVALID_CITATION,
    }
)
