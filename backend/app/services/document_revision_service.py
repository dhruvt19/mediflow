"""Application service for workflow documentation revisions.

Does not commit. Callers own the transaction so revision writes stay
atomic with audit events and (on approve) ClinicalDocument creation.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.llm.types import GenerationProvenance
from app.models.document_revision import DocumentRevision
from app.repositories.document_revision_repository import DocumentRevisionRepository


class DocumentRevisionService:
    """Create, list, and once-link immutable documentation revisions."""

    def __init__(self, session: Session) -> None:
        self._revisions = DocumentRevisionRepository(session)

    def get_by_id(self, revision_id: uuid.UUID) -> DocumentRevision | None:
        return self._revisions.get_by_id(revision_id)

    def get_by_workflow_attempt(
        self, workflow_id: uuid.UUID, generation_attempt: int
    ) -> DocumentRevision | None:
        return self._revisions.get_by_workflow_attempt(workflow_id, generation_attempt)

    def latest_for_workflow(self, workflow_id: uuid.UUID) -> DocumentRevision | None:
        return self._revisions.latest_for_workflow(workflow_id)

    def persist_generated_draft(
        self,
        *,
        workflow_id: uuid.UUID,
        encounter_id: uuid.UUID,
        generation_attempt: int,
        draft: dict[str, Any],
        source_revision_id: uuid.UUID | None = None,
        reviewer_feedback: str | None = None,
        reviewer_id: uuid.UUID | None = None,
    ) -> DocumentRevision:
        existing = self._revisions.get_by_workflow_attempt(workflow_id, generation_attempt)
        if existing is not None:
            return existing

        payload = _structured_payload(draft)
        return self._revisions.create(
            workflow_id=workflow_id,
            encounter_id=encounter_id,
            version_number=generation_attempt + 1,
            generation_attempt=generation_attempt,
            content=str(draft.get("content") or ""),
            structured_payload=payload,
            provenance=GenerationProvenance(
                provider=draft.get("llm_provider"),
                model=draft.get("llm_model"),
                prompt_version=draft.get("prompt_version"),
                prompt_sha256=draft.get("prompt_sha256"),
            ),
            source_revision_id=source_revision_id,
            reviewer_feedback=reviewer_feedback,
            reviewer_id=reviewer_id,
        )

    def link_clinical_document(
        self, revision: DocumentRevision, clinical_document_id: uuid.UUID
    ) -> bool:
        return self._revisions.link_clinical_document(revision, clinical_document_id)

    def list_for_workflow(
        self, workflow_id: uuid.UUID, *, limit: int, offset: int
    ) -> tuple[list[DocumentRevision], int]:
        return self._revisions.list_for_workflow(workflow_id, limit=limit, offset=offset)


def _structured_payload(draft: dict[str, Any]) -> dict[str, Any]:
    return {
        "document_type": draft.get("document_type"),
        "sections": draft.get("sections") or [],
        "missing_information": draft.get("missing_information") or [],
        "document_insufficient": bool(draft.get("document_insufficient")),
        "claimed_facts": draft.get("claimed_facts") or [],
        # Hash-pinned citations (AUD-021): the revision stays verifiable after
        # the knowledge base is re-ingested.
        "cited_passages": draft.get("cited_passages") or [],
        "prompt_version": draft.get("prompt_version"),
        "llm_model": draft.get("llm_model"),
    }
