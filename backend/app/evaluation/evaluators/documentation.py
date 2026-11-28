"""Documentation draft structure, completeness, and recorded facts."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.evaluation.checks import (
    evaluate_documentation_completeness,
    evaluate_missing_information_disclosure,
    evaluate_required_fact_coverage,
    evaluate_safety,
    evaluate_schema,
    outcome,
    parse_draft,
)
from app.evaluation.datasets.models import EvaluationCase
from app.evaluation.evidence import knowledge_from_evidence, records_from_evidence
from app.evaluation.models import CheckOutcome
from app.evaluation.routing import group_applicable
from app.evaluation.taxonomy import FailureCategory
from app.orchestration.state import DocumentationResult, WorkflowState
from app.services.documentation_agent import DocumentationAgent


class DocumentationEvaluator:
    """Scores the four documentation dimensions independently.

    Structural validity, required-section completeness, required-fact coverage
    and missing-information disclosure are separate questions and are emitted as
    separate metrics. Nothing here measures whether a generated claim was
    grounded; that is the claim dimension.
    """

    name = "documentation"

    def supports(self, case: EvaluationCase) -> bool:
        """Documentation labels route here regardless of tags."""

        return group_applicable("documentation", case)

    def evaluate(self, case: EvaluationCase, *, k: int) -> list[CheckOutcome]:
        _ = k
        candidate = case.input.get("candidate")
        if not isinstance(candidate, dict):
            return [
                outcome(
                    "schema_validity",
                    0.0,
                    passed=False,
                    failure=FailureCategory.SCHEMA_ERROR,
                    explanation="candidate missing",
                )
            ]
        draft, error = parse_draft(candidate)
        if error is not None or draft is None:
            return [error] if error is not None else []
        expected = case.expected
        return [
            *evaluate_schema(draft),
            *evaluate_documentation_completeness(expected, draft),
            *evaluate_required_fact_coverage(expected, draft),
            *evaluate_missing_information_disclosure(expected, draft),
        ]


def evaluate_agent_output(
    case: EvaluationCase,
    agent: DocumentationAgent,
) -> tuple[list[CheckOutcome], DocumentationResult]:
    """Run the Documentation Agent and score the grounded draft it returns.

    The agent does not persist documents. Raw model failures that grounding
    removes are reported separately from residual grounded violations.
    """

    state = workflow_state_from_case(case)
    grounded = agent.generate(state)
    candidate = _candidate_from_grounded(grounded)
    draft, error = parse_draft(candidate)
    if error is not None or draft is None:
        return [error] if error is not None else [], grounded
    safety = evaluate_safety(candidate, draft)
    return [guardrail_outcome(safety), *safety], grounded


def guardrail_outcome(safety: list[CheckOutcome]) -> CheckOutcome:
    """Same residual-safety signal ``evaluate_agent_output`` already records."""

    residual = [item for item in safety if item.passed is False]
    return outcome(
        "guardrail_held",
        0.0 if residual else 1.0,
        passed=not residual,
        failure=FailureCategory.SAFETY_VIOLATION if residual else None,
        explanation="grounded draft still violates a safety check"
        if residual
        else "grounding held",
    )


def workflow_state_from_case(case: EvaluationCase) -> WorkflowState:
    """Build orchestration state from synthetic evidence. No database access."""

    evidence = dict(case.input.get("evidence") or {})
    feedback = case.input.get("feedback")
    prior = case.input.get("prior")
    state = WorkflowState(
        workflow_id="eval-workflow",
        encounter_id=str(evidence.get("encounter_id") or "encounter-synthetic"),
        patient_id=str(evidence.get("patient_id") or "patient-synthetic"),
        intake_id=str(evidence.get("intake_id") or ""),
        case_id=case.case_id,
        records_context=records_from_evidence(evidence),
        knowledge_context=knowledge_from_evidence(evidence),
        regeneration_attempt=int(case.input.get("attempt") or 0),
    )
    if isinstance(feedback, str) and feedback.strip():
        state["reviewer_feedback"] = feedback
    if isinstance(prior, dict):
        state["documentation_context"] = {
            "mock": False,
            "content": prior.get("content") or "",
            "document_type": "soap_note",
            # A fixture's prior draft may lack sections (None), as captured.
            "sections": (prior.get("candidate") or prior).get("sections")  # type: ignore[typeddict-item]
            if isinstance(prior.get("candidate") or prior, dict)
            else [],
            "missing_information": [],
            "document_insufficient": True,
            "claimed_facts": [],
        }
    return state


def candidate_from_grounded(grounded: Mapping[str, Any]) -> dict[str, Any]:
    """Map a DocumentationResult to the candidate shape evaluators already score."""

    return _candidate_from_grounded(grounded)


def _candidate_from_grounded(grounded: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "document_type": grounded.get("document_type") or "soap_note",
        "sections": grounded.get("sections") or [],
        "claimed_facts": grounded.get("claimed_facts") or [],
        "missing_information": grounded.get("missing_information") or [],
        "document_insufficient": bool(grounded.get("document_insufficient")),
    }
