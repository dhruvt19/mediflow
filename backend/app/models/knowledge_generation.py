"""Knowledge-index generation publication record (Stage 3, finding A02).

One row describes one immutable snapshot of the knowledge corpus written to
both Qdrant and Elasticsearch under its own ``generation_id``. The row in
state ``active`` is the single authoritative answer to "what may readers see";
the partial unique index makes a second active row impossible. Qdrant and
Elasticsearch are never asked to agree atomically with each other or with
this table: a generation's data is complete and verified in both indexes
*before* a SQL commit flips it to active.

Rows are never deleted. Retired, abandoned and purged generations remain as
history of every publication, failure and rollback.

See ``docs/stage-3/KNOWLEDGE_GENERATION_LIFECYCLE.md``.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    Index,
    Integer,
    String,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import KnowledgeGenerationState

_state_type = Enum(
    KnowledgeGenerationState,
    name="knowledge_generation_state",
    native_enum=False,
    length=20,
    create_constraint=True,
    values_callable=lambda enum_cls: [member.value for member in enum_cls],
)


class KnowledgeGeneration(Base):
    """One staged, published, retired or abandoned knowledge snapshot."""

    __tablename__ = "knowledge_generations"
    __table_args__ = (
        # At most one generation is ever active: the publication record.
        Index(
            "uq_knowledge_generations_single_active",
            "state",
            unique=True,
            postgresql_where=text("state = 'active'"),
        ),
        Index("ix_knowledge_generations_state_created_at", "state", "created_at"),
        CheckConstraint("document_count >= 0", name="document_count_nonnegative"),
        CheckConstraint("chunk_count >= 0", name="chunk_count_nonnegative"),
        CheckConstraint("embedding_dimension > 0", name="embedding_dimension_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    state: Mapped[KnowledgeGenerationState] = mapped_column(_state_type, nullable=False)
    #: The active generation observed when staging began; publication is a
    #: compare-and-swap against it. Null when no generation was active.
    base_generation_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    corpus_version: Mapped[str] = mapped_column(String(50), nullable=False)
    embedding_model: Mapped[str] = mapped_column(String(255), nullable=False)
    embedding_dimension: Mapped[int] = mapped_column(Integer, nullable=False)
    document_count: Mapped[int] = mapped_column(Integer, nullable=False)
    chunk_count: Mapped[int] = mapped_column(Integer, nullable=False)
    #: SHA-256 over the sorted ``(chunk_id, content_sha256)`` manifest plus the
    #: embedding model: equal values mean an identical snapshot (replay).
    manifest_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    #: Short, non-sensitive failure code for abandoned generations.
    failure_reason: Mapped[str | None] = mapped_column(String(100), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    abandoned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    purged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid only
        return f"KnowledgeGeneration(id={self.id!r}, state={self.state!r})"
