"""Adapt the Phase 5 golden dataset without modifying it."""

from __future__ import annotations

import json
from pathlib import Path

from app.evaluation.datasets.models import EvaluationCase, EvaluationDataset
from app.evaluation.errors import DatasetValidationError
from app.evaluation.paths import golden_dataset_path
from app.evaluation.taxonomy import CaseType


def load_golden_retrieval_dataset(path: Path | None = None) -> EvaluationDataset:
    """Convert approved golden queries into retrieval cases.

    Rankings are not copied. A live or injected ranking source supplies them.
    The golden file is read only.
    """

    golden_path = path or golden_dataset_path()
    if not golden_path.is_file():
        raise DatasetValidationError("Phase 5 golden dataset was not found.")
    try:
        payload = json.loads(golden_path.read_text(encoding="utf-8"))
        queries = payload["queries"]
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise DatasetValidationError("Phase 5 golden dataset could not be read.") from exc
    if not isinstance(queries, list) or not queries:
        raise DatasetValidationError("Phase 5 golden dataset has no queries.")
    cases: list[EvaluationCase] = []
    for item in queries:
        query_id = str(item["query_id"])
        expected = list(item.get("expected_chunk_ids") or [])
        if not expected:
            raise DatasetValidationError(f"Golden query {query_id} has no expected chunks.")
        cases.append(
            EvaluationCase(
                case_id=_case_id(query_id),
                case_type=CaseType.RETRIEVAL_HARD,
                tags=["retrieval", "phase5_golden"],
                input={
                    "query": item["query"],
                    "metadata_filters": item.get("metadata_filters") or {},
                    "golden_query_id": query_id,
                },
                expected={"evidence_ids": expected},
                metadata={
                    "synthetic": True,
                    "deidentified": True,
                    "ranking_source": "external",
                    "source_dataset": "phase5_golden",
                    "source_version": str(payload.get("dataset_version") or ""),
                    "corpus_version": str(payload.get("corpus_version") or ""),
                },
            )
        )
    return EvaluationDataset(
        name="phase5_golden_retrieval",
        version=str(payload.get("dataset_version") or "0.0.0"),
        description="Read-only view of the Phase 5 golden retrieval labels.",
        cases=cases,
    )


def _case_id(query_id: str) -> str:
    safe = "".join(ch if ch.isalnum() else "-" for ch in query_id.casefold()).strip("-")
    return f"golden-{safe}"
