"""Load and validate evaluation datasets. Does not modify the files."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import ValidationError

from app.evaluation.datasets.models import EvaluationCase, EvaluationDataset
from app.evaluation.errors import DatasetValidationError

_RETRIEVAL_STRATEGIES = ("lexical", "semantic", "hybrid", "hybrid_rerank")


def load_dataset(path: Path) -> EvaluationDataset:
    """Load a dataset file and enforce Phase 10 structural rules."""

    if not path.is_file():
        raise DatasetValidationError(f"Dataset file not found: {path.name}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise DatasetValidationError("Dataset file is not valid JSON.") from exc
    try:
        dataset = EvaluationDataset.model_validate(payload)
    except ValidationError as exc:
        loc = ".".join(str(part) for part in exc.errors()[0].get("loc", ()))
        raise DatasetValidationError(f"Dataset failed validation at {loc}.") from exc
    _validate_cases(dataset)
    return dataset


def _validate_cases(dataset: EvaluationDataset) -> None:
    for case in dataset.cases:
        if case.has_tag("retrieval"):
            _validate_retrieval_case(case)
        needs_evidence = case.has_tag("documentation") or case.has_tag("grounding")
        if needs_evidence and "evidence" not in case.input and not case.input.get("limit_check"):
            raise DatasetValidationError(f"{case.case_id} is missing input.evidence for grounding.")


def _validate_retrieval_case(case: EvaluationCase) -> None:
    evidence_ids = case.expected.get("evidence_ids")
    if not isinstance(evidence_ids, list) or not evidence_ids:
        raise DatasetValidationError(f"{case.case_id} is missing expected.evidence_ids.")
    source = str(case.metadata.get("ranking_source") or "captured")
    if source != "captured":
        return
    rankings = case.input.get("strategy_rankings")
    if not isinstance(rankings, dict):
        raise DatasetValidationError(f"{case.case_id} is missing strategy_rankings.")
    for strategy in _RETRIEVAL_STRATEGIES:
        ranked = rankings.get(strategy)
        if not isinstance(ranked, list) or not all(isinstance(item, str) for item in ranked):
            raise DatasetValidationError(
                f"{case.case_id} rankings for {strategy} must be a list of ids."
            )
