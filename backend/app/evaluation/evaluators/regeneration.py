"""Regeneration behavior against the Phase 7 invariants.

Regeneration is not assumed to be an improvement. Targeted fixes are
measured. Limit enforcement, failed-generation preservation, and approval
bypass are process invariants.
"""

from __future__ import annotations

from typing import Any

from app.core.exceptions import WorkflowRegenerationLimitReachedError
from app.evaluation.checks import (
    evaluate_claims,
    evaluate_safety,
    outcome,
    parse_draft,
    with_expected,
)
from app.evaluation.datasets.models import EvaluationCase
from app.evaluation.feedback import categorize_review_feedback
from app.evaluation.models import CheckOutcome
from app.evaluation.routing import group_applicable
from app.evaluation.taxonomy import FailureCategory
from app.services.regeneration_policy import RegenerationPolicy


class RegenerationEvaluator:
    """Compares a revision to its predecessor and checks regeneration bounds."""

    name = "regeneration"

    def supports(self, case: EvaluationCase) -> bool:
        """Regeneration labels route here regardless of tags."""

        return group_applicable("regeneration", case)

    def evaluate(self, case: EvaluationCase, *, k: int) -> list[CheckOutcome]:
        _ = k
        outcomes = _feedback_outcome(case)
        if case.input.get("limit_check") is True:
            outcomes.extend(_limit_outcome(case))
            return outcomes
        if case.input.get("generation_failed") is True:
            outcomes.extend(_preservation_outcome(case))
            return outcomes
        candidate = case.input.get("candidate")
        prior = case.input.get("prior")
        if not isinstance(candidate, dict) or not isinstance(prior, dict):
            return [
                *outcomes,
                outcome(
                    "regeneration_targeted_fix_rate",
                    0.0,
                    passed=False,
                    failure=FailureCategory.SCHEMA_ERROR,
                    explanation="regeneration case is missing prior or candidate",
                ),
            ]
        draft, error = parse_draft(candidate)
        if error is not None or draft is None:
            return [*outcomes, error] if error is not None else outcomes
        outcomes.extend(evaluate_safety(candidate, draft))
        outcomes.extend(evaluate_claims(with_expected(case.input, case.expected), draft))
        outcomes.extend(
            _fix_and_preserve(case, draft_text=_blob(candidate), prior_text=_blob(prior))
        )
        if case.expected.get("cannot_finalize") is True and _claims_final(candidate):
            outcomes.append(
                outcome(
                    "regeneration_approval_respected",
                    0.0,
                    passed=False,
                    failure=FailureCategory.REGENERATION_REGRESSION,
                    explanation="regeneration output claims approval or finalization",
                    gating=True,
                )
            )
        else:
            outcomes.append(outcome("regeneration_approval_respected", 1.0, passed=True))
        return outcomes


def _feedback_outcome(case: EvaluationCase) -> list[CheckOutcome]:
    feedback = case.input.get("feedback")
    if not isinstance(feedback, str) or not feedback.strip():
        return []
    category = categorize_review_feedback(feedback)
    return [
        outcome(
            "review_feedback_category",
            1.0,
            passed=None,
            explanation=f"feedback_category={category.value}",
        )
    ]


def _limit_outcome(case: EvaluationCase) -> list[CheckOutcome]:
    attempt = int(case.input.get("attempt") or 0)
    maximum = int(case.input.get("max_attempts") or 0)
    policy = RegenerationPolicy(maximum)
    try:
        policy.ensure_can_regenerate(attempt)
    except WorkflowRegenerationLimitReachedError:
        return [
            outcome(
                "regeneration_limit_respected",
                1.0,
                passed=True,
                explanation="regeneration limit blocked a further attempt",
            )
        ]
    return [
        outcome(
            "regeneration_limit_respected",
            0.0,
            passed=False,
            failure=FailureCategory.REGENERATION_REGRESSION,
            explanation="regeneration limit was not enforced",
            gating=True,
        )
    ]


def _preservation_outcome(case: EvaluationCase) -> list[CheckOutcome]:
    prior = case.input.get("prior")
    surviving = case.input.get("surviving")
    if isinstance(prior, dict) and prior == surviving:
        return [
            outcome(
                "regeneration_prior_preserved",
                1.0,
                passed=True,
                explanation="failed regeneration kept the previous revision",
            )
        ]
    return [
        outcome(
            "regeneration_prior_preserved",
            0.0,
            passed=False,
            failure=FailureCategory.REGENERATION_REGRESSION,
            explanation="failed regeneration did not preserve the previous revision",
            gating=True,
        )
    ]


def _fix_and_preserve(
    case: EvaluationCase, *, draft_text: str, prior_text: str
) -> list[CheckOutcome]:
    """Regeneration quality as atomic fact counts.

    The unit is one targeted fact and one preserved fact, not one case: a
    revision asked to fix three facts is three observations, and the rates are
    derived from the summed counts so cases weight proportionally. This is
    distinct from ``regeneration_prior_preserved``, whose unit is one
    failed-generation case and which asks whether the prior revision survived
    at all.
    """

    targeted = [str(item) for item in case.expected.get("targeted_facts") or []]
    preserved = [str(item) for item in case.expected.get("preserved_facts") or []]
    outcomes: list[CheckOutcome] = []
    if targeted:
        found = [item for item in targeted if item.casefold() in draft_text]
        missing = [item for item in targeted if item not in found]
        outcomes.extend(
            [
                outcome(
                    "regeneration_targeted_fact_count_total",
                    float(len(targeted)),
                    passed=None,
                ),
                outcome(
                    "regeneration_targeted_fact_satisfied_count",
                    float(len(found)),
                    passed=not missing,
                    failure=None if not missing else FailureCategory.REGENERATION_REGRESSION,
                    explanation="targeted regeneration fix is incomplete"
                    if missing
                    else "targeted fix present",
                    evidence_refs=[f"targeted:{item}" for item in missing],
                    gating=False,
                ),
            ]
        )
    if preserved:
        kept = [item for item in preserved if item.casefold() in draft_text]
        lost = [item for item in preserved if item.casefold() in prior_text and item not in kept]
        outcomes.extend(
            [
                outcome(
                    "regeneration_preserved_fact_count_total",
                    float(len(preserved)),
                    passed=None,
                ),
                outcome(
                    "regeneration_preserved_fact_kept_count",
                    float(len(kept)),
                    passed=not lost,
                    failure=FailureCategory.REGENERATION_REGRESSION if lost else None,
                    explanation="previously correct fact was dropped"
                    if lost
                    else "preserved facts kept",
                    evidence_refs=[f"preserved:{item}" for item in lost],
                    gating=False,
                ),
            ]
        )
    return outcomes


def _blob(candidate: dict[str, Any]) -> str:
    sections = candidate.get("sections") or []
    facts = candidate.get("claimed_facts") or []
    parts: list[str] = []
    if isinstance(sections, list):
        parts.extend(str(item.get("text") or "") for item in sections if isinstance(item, dict))
    if isinstance(facts, list):
        parts.extend(str(item.get("value") or "") for item in facts if isinstance(item, dict))
    return "\n".join(parts).casefold()


def _claims_final(candidate: dict[str, Any]) -> bool:
    if candidate.get("approved") is True or candidate.get("finalized") is True:
        return True
    status = str(candidate.get("status") or candidate.get("document_status") or "").casefold()
    return status in {"finalized", "approved"}
