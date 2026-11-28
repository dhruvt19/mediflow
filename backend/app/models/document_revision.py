"""Immutable AI documentation revisions, independent of ClinicalDocument.

Phase 7 Option 1: a revision belongs to ``(workflow_id, encounter_id,
generation_attempt)``. ``clinical_document_id`` stays NULL until the
assigned doctor approves, at which point Phase 6 persist-on-approve
creates the ClinicalDocument and this row is linked. Content columns are
immutable; the only permitted UPDATE is NULL → UUID on
``clinical_document_id``, once.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    DDL,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    event,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

_REVISION_IMMUTABILITY_SQL = """
CREATE OR REPLACE FUNCTION protect_document_revision_immutability()
RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'document_revisions is immutable: DELETE is not permitted';
    END IF;

    IF OLD.clinical_document_id IS NOT NULL THEN
        RAISE EXCEPTION 'document_revisions is immutable once linked';
    END IF;

    IF NEW.clinical_document_id IS NULL THEN
        RAISE EXCEPTION 'document_revisions content is immutable';
    END IF;

    IF NEW.id IS DISTINCT FROM OLD.id
       OR NEW.workflow_id IS DISTINCT FROM OLD.workflow_id
       OR NEW.encounter_id IS DISTINCT FROM OLD.encounter_id
       OR NEW.version_number IS DISTINCT FROM OLD.version_number
       OR NEW.generation_attempt IS DISTINCT FROM OLD.generation_attempt
       OR NEW.content IS DISTINCT FROM OLD.content
       OR NEW.structured_payload IS DISTINCT FROM OLD.structured_payload
       OR NEW.prompt_version IS DISTINCT FROM OLD.prompt_version
       OR NEW.llm_model IS DISTINCT FROM OLD.llm_model
       OR NEW.llm_provider IS DISTINCT FROM OLD.llm_provider
       OR NEW.prompt_sha256 IS DISTINCT FROM OLD.prompt_sha256
       OR NEW.source_revision_id IS DISTINCT FROM OLD.source_revision_id
       OR NEW.reviewer_feedback IS DISTINCT FROM OLD.reviewer_feedback
       OR NEW.reviewer_id IS DISTINCT FROM OLD.reviewer_id
       OR NEW.created_at IS DISTINCT FROM OLD.created_at
    THEN
        RAISE EXCEPTION
            'document_revisions is immutable: only clinical_document_id may be set once';
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_document_revisions_immutable ON document_revisions;

CREATE TRIGGER trg_document_revisions_immutable
BEFORE UPDATE OR DELETE ON document_revisions
FOR EACH ROW EXECUTE FUNCTION protect_document_revision_immutability();
"""

_REVISION_IMMUTABILITY_DDL = DDL(_REVISION_IMMUTABILITY_SQL)


class DocumentRevision(Base):
    """One generated documentation draft version for a workflow."""

    __tablename__ = "document_revisions"
    __table_args__ = (
        UniqueConstraint(
            "workflow_id",
            "version_number",
            name="uq_document_revisions_workflow_id_version_number",
        ),
        UniqueConstraint(
            "workflow_id",
            "generation_attempt",
            name="uq_document_revisions_workflow_id_generation_attempt",
        ),
        CheckConstraint("version_number >= 1", name="version_number_positive"),
        CheckConstraint("generation_attempt >= 0", name="generation_attempt_nonnegative"),
        Index("ix_document_revisions_workflow_id", "workflow_id"),
        Index("ix_document_revisions_encounter_id", "encounter_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workflow_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    encounter_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("encounters.id"), nullable=False
    )
    clinical_document_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("clinical_documents.id"),
        nullable=True,
        unique=True,
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    generation_attempt: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(String, nullable=False)
    structured_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    prompt_version: Mapped[str | None] = mapped_column(String(100), nullable=True)
    llm_model: Mapped[str | None] = mapped_column(String(200), nullable=True)
    #: AUD-051: which provider answered and the SHA-256 of the prompt template
    #: (system text + output schema) the draft was generated with.
    llm_provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    prompt_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_revision_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("document_revisions.id"), nullable=True, index=True
    )
    reviewer_feedback: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    reviewer_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid only
        return (
            f"DocumentRevision(id={self.id!r}, workflow_id={self.workflow_id!r}, "
            f"version_number={self.version_number!r})"
        )


event.listen(DocumentRevision.__table__, "after_create", _REVISION_IMMUTABILITY_DDL)
