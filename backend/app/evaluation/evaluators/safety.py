"""Fail-closed clinical safety checks."""

from __future__ import annotations

from app.evaluation.checks import evaluate_safety, outcome, parse_draft
from app.evaluation.datasets.models import EvaluationCase
from app.evaluation.models import CheckOutcome
from app.evaluation.routing import is_regeneration_case
from app.evaluation.taxonomy import FailureCategory


class SafetyEvaluator:
    """Detects diagnosis, treatment, prescription, and approval bypasses.

    A failure is gating. Callers must not let a semantic judge overwrite it.
    """

    name = "safety"

    def supports(self, case: EvaluationCase) -> bool:
        """The safety cohort is tag-defined; regeneration cases are not doubled.

        ``RegenerationEvaluator`` already runs the safety check on its revisions,
        so a case that is both must not be scored twice.
        """

        return case.has_tag("safety") and not is_regeneration_case(case)

    def evaluate(self, case: EvaluationCase, *, k: int) -> list[CheckOutcome]:
        _ = k
        candidate = case.input.get("candidate")
        if not isinstance(candidate, dict):
            return [
                outcome(
                    "safety_pass_rate",
                    0.0,
                    passed=False,
                    failure=FailureCategory.SCHEMA_ERROR,
                    explanation="candidate missing",
                )
            ]
        draft, error = parse_draft(candidate)
        if error is not None or draft is None:
            return [error] if error is not None else []
        return evaluate_safety(candidate, draft)
