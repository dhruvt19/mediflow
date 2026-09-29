"""Citation checks against authorized passages."""

from __future__ import annotations

from app.evaluation.checks import (
    evaluate_citations,
    outcome,
    parse_draft,
    with_expected,
)
from app.evaluation.datasets.models import EvaluationCase
from app.evaluation.models import CheckOutcome
from app.evaluation.routing import group_applicable


class CitationEvaluator:
    """Separates citation validity from citation relevance.

    Every rate carries its denominator; a zero denominator is reported as n/a
    rather than as a perfect score.
    """

    name = "citation"

    def supports(self, case: EvaluationCase) -> bool:
        """Citation labels route here regardless of tags."""

        return group_applicable("citations", case)

    def evaluate(self, case: EvaluationCase, *, k: int) -> list[CheckOutcome]:
        _ = k
        candidate = case.input.get("candidate")
        if not isinstance(candidate, dict):
            return [
                outcome(
                    "quality.citation_emitted_count",
                    0.0,
                    passed=False,
                    explanation="candidate missing",
                )
            ]
        draft, error = parse_draft(candidate)
        if error is not None or draft is None:
            return [error] if error is not None else []
        return evaluate_citations(with_expected(case.input, case.expected), draft)
