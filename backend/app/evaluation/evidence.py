"""Build the record and knowledge views Phase 6 grounding already understands.

Evaluation does not query the database. Callers pass synthetic evidence
from the dataset.
"""

from __future__ import annotations

from typing import Any

from app.llm.fact_assertion import FactEvidence
from app.llm.grounding import (
    allowed_chunk_ids,
    allowed_patient_source_ids,
    record_fact_corpus,
)
from app.orchestration.state import KnowledgeRetrievalResult, RecordsRetrievalResult


def records_from_evidence(evidence: dict[str, Any]) -> RecordsRetrievalResult:
    """Map a dataset evidence block onto the records retrieval shape."""

    patient = dict(evidence.get("patient") or {})
    intake_id = str(evidence.get("intake_id") or "")
    patient_id = str(evidence.get("patient_id") or patient.get("id") or "")
    encounter_id = str(evidence.get("encounter_id") or "")
    return {
        "mock": False,
        "summary": "evaluation",
        "source": "evaluation_fixture",
        "retrieved_at": "evaluation",
        # Fixture demographics may be absent: they stay None, as the dataset
        # states them, rather than being invented to satisfy PatientContext.
        "patient_context": {  # type: ignore[typeddict-item]
            "id": patient_id,
            "first_name": patient.get("first_name"),
            "last_name": patient.get("last_name"),
            "date_of_birth": patient.get("date_of_birth"),
            "sex": patient.get("sex"),
        },
        # A fixture may omit the encounter reason (None), unlike a stored visit.
        "encounter_context": {  # type: ignore[typeddict-item]
            "id": encounter_id,
            "patient_id": patient_id,
            "assigned_doctor_id": "eval-clinician",
            "status": "in_progress",
            "reason": evidence.get("encounter_reason"),
            "created_at": "evaluation",
        },
        "intake_context": {
            "id": intake_id,
            "encounter_id": encounter_id,
            "structured_fields": dict(evidence.get("intake_fields") or {}),
            "validation_status": "complete",
            "created_at": "evaluation",
        },
        "clinical_documents": [],
        "appointments": [],
        "source_metadata": [
            {
                "source_type": "intake_record",
                "source_id": intake_id,
                "record_type": "intake_record",
            }
        ]
        if intake_id
        else [],
    }


def knowledge_from_evidence(evidence: dict[str, Any]) -> KnowledgeRetrievalResult:
    passages: list[dict[str, Any]] = []
    for item in evidence.get("passages") or []:
        if not isinstance(item, dict):
            continue
        passages.append(
            {
                "chunk_id": item.get("chunk_id"),
                "document_id": item.get("document_id") or "synthetic-doc",
                "title": item.get("title") or "Synthetic passage",
                "text": item.get("text") or "",
                "section": item.get("section") or "body",
                "source": "evaluation_fixture",
                "version": item.get("version") or "1.0.0",
                "effective_date": "2026-01-01",
                "document_type": "guideline",
                "category": "evaluation",
                "department": "evaluation",
                "tags": [],
                "source_reference": item.get("chunk_id"),
                "final_rank": item.get("final_rank") or 1,
            }
        )
    return {
        "mock": False,
        "summary": "evaluation",
        "source": "evaluation_fixture",
        "query": str(evidence.get("query") or ""),
        "evidence_found": bool(passages),
        # Fixture passages may omit ids (None) that indexed passages always carry.
        "passages": passages,  # type: ignore[typeddict-item]
        "retrieval_request_id": "evaluation",
        "prompt_version": "evaluation",
    }


def authorized_corpus(evidence: dict[str, Any]) -> str:
    return record_fact_corpus(records_from_evidence(evidence))


def fact_evidence(evidence: dict[str, Any]) -> FactEvidence:
    """The structured assertion view a claim is classified against.

    Structured record fields are read as a mapping and never flattened: the
    field label is only known from the key, so flattening would destroy the
    information that keeps a medication claim from matching an allergy.
    """

    return FactEvidence.from_records(
        records_from_evidence(evidence), knowledge_from_evidence(evidence)
    )


def authorized_source_ids(evidence: dict[str, Any]) -> set[str]:
    return allowed_patient_source_ids(records_from_evidence(evidence))


def authorized_chunk_ids(evidence: dict[str, Any]) -> set[str]:
    return allowed_chunk_ids(knowledge_from_evidence(evidence))


def passage_text(evidence: dict[str, Any], chunk_id: str) -> str:
    for item in evidence.get("passages") or []:
        if isinstance(item, dict) and item.get("chunk_id") == chunk_id:
            return str(item.get("text") or "")
    return ""
