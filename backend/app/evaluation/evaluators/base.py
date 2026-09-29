"""Evaluator protocol."""

from __future__ import annotations

from typing import Protocol

from app.evaluation.datasets.models import EvaluationCase
from app.evaluation.models import CheckOutcome


class Evaluator(Protocol):
    """Evaluates one quality dimension."""

    name: str

    def supports(self, case: EvaluationCase) -> bool: ...

    def evaluate(self, case: EvaluationCase, *, k: int) -> list[CheckOutcome]: ...
