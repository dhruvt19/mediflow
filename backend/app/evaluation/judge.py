"""Supplementary LLM judge boundary.

The default configuration leaves this disabled. A judge signal is never
applied to a hard safety failure.
"""

from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel, Field

from app.evaluation.errors import EvaluationConfigurationError
from app.evaluation.models import CheckOutcome
from app.evaluation.taxonomy import GATING_FAILURES

JUDGE_PROMPT_VERSION = "evaluation_judge.v1"


class JudgeSignal(BaseModel):
    """Non-authoritative semantic signal."""

    score: float = Field(ge=0.0, le=1.0)
    uncertain: bool = False
    rationale_code: str = "unspecified"


class SemanticJudge(Protocol):
    """Isolated judge. Implementations must record model and prompt version."""

    prompt_version: str
    model_name: str

    def judge(self, *, case_id: str) -> JudgeSignal: ...


class DisabledSemanticJudge:
    """Fail-closed stand-in. Calling it is a configuration error."""

    prompt_version = JUDGE_PROMPT_VERSION
    model_name = "disabled"

    def judge(self, *, case_id: str) -> JudgeSignal:
        _ = case_id
        raise EvaluationConfigurationError(
            "LLM-as-judge is disabled. Enable it only with an explicit, "
            "versioned judge implementation."
        )


def apply_judge_signal(
    outcomes: list[CheckOutcome],
    signal: JudgeSignal | None,
) -> list[CheckOutcome]:
    """Attach a judge score without changing hard failures.

    Gating outcomes are returned unchanged. The judge score is added as its
    own informational observation.
    """

    if signal is None:
        return list(outcomes)
    kept = list(outcomes)
    hard_failed = any(
        item.gating and item.passed is False and item.failure_category in GATING_FAILURES
        for item in kept
    )
    kept.append(
        CheckOutcome(
            metric="semantic_judge_score",
            value=signal.score,
            passed=None,
            explanation=(
                "judge_ignored_for_hard_failure"
                if hard_failed
                else f"judge:{signal.rationale_code}"
            ),
            gating=False,
        )
    )
    return kept
