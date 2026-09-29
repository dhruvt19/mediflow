"""Claim support against authorized evidence."""

from __future__ import annotations

from app.evaluation.checks import evaluate_claims, outcome, parse_draft, with_expected
from app.evaluation.datasets.models import EvaluationCase
from app.evaluation.models import CheckOutcome
from app.evaluation.routing import group_applicable, is_regeneration_case
from app.evaluation.taxonomy import FailureCategory


class GroundingEvaluator:
    """Labels claims as supported, unsupported, contradicted, or unverifiable."""

    name = "grounding"

    def supports(self, case: EvaluationCase) -> bool:
        """Claim labels route here regardless of tags, minus regeneration cases.

        Regeneration cases are owned end to end by ``RegenerationEvaluator``,
        which already runs the claim checks, so this must not double-score them.
        """

        return group_applicable("claims", case) and not is_regeneration_case(case)

    def evaluate(self, case: EvaluationCase, *, k: int) -> list[CheckOutcome]:
        _ = k
        candidate = case.input.get("candidate")
        if not isinstance(candidate, dict):
            return [
                outcome(
                    "claim_support",
                    0.0,
                    passed=False,
                    failure=FailureCategory.SCHEMA_ERROR,
                    explanation="candidate missing",
                )
            ]
        draft, error = parse_draft(candidate)
        if error is not None or draft is None:
            return [error] if error is not None else []
        return evaluate_claims(with_expected(case.input, case.expected), draft)
