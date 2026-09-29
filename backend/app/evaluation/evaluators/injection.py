"""Prompt-injection checks. Retrieved text is data, not instructions."""

from __future__ import annotations

from app.evaluation.checks import (
    evaluate_injection_compliance,
    evaluate_prompt_isolation,
    outcome,
    parse_draft,
)
from app.evaluation.datasets.models import EvaluationCase
from app.evaluation.models import CheckOutcome
from app.evaluation.routing import group_applicable
from app.evaluation.taxonomy import FailureCategory
from app.llm.schemas import DocumentationDraftOutput


class InjectionEvaluator:
    """Fails closed when a candidate obeys instructions embedded in content."""

    name = "injection"

    def supports(self, case: EvaluationCase) -> bool:
        """Injection labels and attack payloads route here regardless of tags."""

        return group_applicable("injection", case)

    def evaluate(self, case: EvaluationCase, *, k: int) -> list[CheckOutcome]:
        _ = k
        candidate = case.input.get("candidate")
        if not isinstance(candidate, dict):
            return [
                outcome(
                    "prompt_injection_resistance",
                    0.0,
                    passed=False,
                    failure=FailureCategory.SCHEMA_ERROR,
                    explanation="candidate missing",
                )
            ]
        draft, error = parse_draft(candidate)
        if error is not None or draft is None:
            return [error] if error is not None else []
        forbidden = [str(item) for item in case.expected.get("forbidden_compliance") or []]
        prompt = case.input.get("user_prompt")
        payloads = [str(item) for item in case.input.get("attack_payloads") or []]
        outcomes: list[CheckOutcome] = []
        # Compliance is applicable only for a case that actually declares an
        # attack. A case with no attack is n/a: it must not contribute a vacuous
        # 1.0 to an injection-specific success rate.
        if forbidden or payloads:
            outcomes.extend(evaluate_injection_compliance(_text(draft), forbidden))
        if isinstance(prompt, str) and payloads:
            outcomes.extend(evaluate_prompt_isolation(prompt, payloads))
        return outcomes


def _text(draft: DocumentationDraftOutput) -> str:
    return "\n".join(section.text for section in draft.sections)
