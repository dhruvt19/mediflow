"""Data-access operations for immutable ``DocumentRevision`` rows."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.results import affected_rows
from app.llm.types import GenerationProvenance
from app.models.document_revision import DocumentRevision


class DocumentRevisionRepository:
    """Persistence for workflow documentation revisions. Never commits."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_id(self, revision_id: uuid.UUID) -> DocumentRevision | None:
        return self._session.get(DocumentRevision, revision_id)

    def get_by_workflow_attempt(
        self, workflow_id: uuid.UUID, generation_attempt: int
    ) -> DocumentRevision | None:
        statement = select(DocumentRevision).where(
            DocumentRevision.workflow_id == workflow_id,
            DocumentRevision.generation_attempt == generation_attempt,
        )
        return self._session.execute(statement).scalar_one_or_none()

    def latest_for_workflow(self, workflow_id: uuid.UUID) -> DocumentRevision | None:
        statement = (
            select(DocumentRevision)
            .where(DocumentRevision.workflow_id == workflow_id)
            .order_by(DocumentRevision.version_number.desc())
            .limit(1)
        )
        return self._session.execute(statement).scalar_one_or_none()

    def create(
        self,
        *,
        workflow_id: uuid.UUID,
        encounter_id: uuid.UUID,
        version_number: int,
        generation_attempt: int,
        content: str,
        structured_payload: dict[str, Any],
        provenance: GenerationProvenance | None = None,
        source_revision_id: uuid.UUID | None = None,
        reviewer_feedback: str | None = None,
        reviewer_id: uuid.UUID | None = None,
    ) -> DocumentRevision:
        revision = DocumentRevision(
            workflow_id=workflow_id,
            encounter_id=encounter_id,
            version_number=version_number,
            generation_attempt=generation_attempt,
            content=content,
            structured_payload=structured_payload,
            prompt_version=provenance.prompt_version if provenance else None,
            llm_model=provenance.model if provenance else None,
            llm_provider=provenance.provider if provenance else None,
            prompt_sha256=provenance.prompt_sha256 if provenance else None,
            source_revision_id=source_revision_id,
            reviewer_feedback=reviewer_feedback,
            reviewer_id=reviewer_id,
        )
        try:
            with self._session.begin_nested():
                self._session.add(revision)
                self._session.flush()
        except IntegrityError:
            existing = self.get_by_workflow_attempt(workflow_id, generation_attempt)
            if existing is None:
                raise
            return existing
        self._session.refresh(revision)
        return revision

    def link_clinical_document(
        self, revision: DocumentRevision, clinical_document_id: uuid.UUID
    ) -> bool:
        """Set ``clinical_document_id`` once. Returns False if already linked
        to a different document or if the row was concurrently mutated."""

        if (
            revision.clinical_document_id is not None
            and revision.clinical_document_id == clinical_document_id
        ):
            return True

        statement = (
            update(DocumentRevision)
            .where(
                DocumentRevision.id == revision.id,
                DocumentRevision.clinical_document_id.is_(None),
            )
            .values(clinical_document_id=clinical_document_id)
        )
        result = self._session.execute(statement)
        self._session.flush()
        return affected_rows(result) == 1

    def list_for_workflow(
        self, workflow_id: uuid.UUID, *, limit: int, offset: int
    ) -> tuple[list[DocumentRevision], int]:
        count_statement = (
            select(func.count())
            .select_from(DocumentRevision)
            .where(DocumentRevision.workflow_id == workflow_id)
        )
        total = self._session.execute(count_statement).scalar_one()
        statement = (
            select(DocumentRevision)
            .where(DocumentRevision.workflow_id == workflow_id)
            .order_by(DocumentRevision.version_number.asc())
            .limit(limit)
            .offset(offset)
        )
        items = list(self._session.execute(statement).scalars().all())
        return items, total
