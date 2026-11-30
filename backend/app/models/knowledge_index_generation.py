"""Which ingestion generation of the knowledge base is live (AUD-021).

Qdrant and Elasticsearch cannot be updated atomically together. Every
ingestion run therefore writes a *new generation* of chunks beside the live
one, verifies both stores hold it completely, and only then makes it the
active generation here - one PostgreSQL transaction, so the switch is atomic
for every reader. Retrieval filters on the active generation, so:

* after a successful re-ingestion no chunk of the previous version can be
  retrieved, even before the old copies are deleted;
* a run that fails in either store never becomes active: the previous
  generation keeps serving and the partial build is deleted.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import DateTime, Enum, Index, Integer, String, Uuid, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class GenerationStatus(StrEnum):
    BUILDING = "building"
    ACTIVE = "active"
    RETIRED = "retired"
    FAILED = "failed"


_status_type = Enum(
    GenerationStatus,
    name="knowledge_generation_status",
    native_enum=False,
    length=16,
    create_constraint=True,
    values_callable=lambda enum_cls: [member.value for member in enum_cls],
)


class KnowledgeIndexGeneration(Base):
    __tablename__ = "knowledge_index_generations"
    __table_args__ = (
        # At most one live generation, enforced by the database.
        Index(
            "uq_knowledge_index_generations_single_active",
            "status",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    #: The label stamped on every chunk of this generation.
    generation: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    status: Mapped[GenerationStatus] = mapped_column(_status_type, nullable=False)
    corpus_version: Mapped[str] = mapped_column(String(64), nullable=False)
    chunk_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    #: AUD-051 (AI-21): the embedding model that wrote this generation. Retrieval
    #: refuses to query it with a different model, even of the same dimension.
    embedding_model: Mapped[str | None] = mapped_column(String(200), nullable=True)
    embedding_dimension: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
