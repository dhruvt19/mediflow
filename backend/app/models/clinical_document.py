"""Clinical document persistence model.

Phase 2 documents are manually authored by the assigned doctor — there is
no AI drafting. ``version`` is an optimistic-concurrency token: every state
transition is written as ``UPDATE ... WHERE id = :id AND version = :expected``
and the caller must treat "0 rows updated" as a 409 Conflict. This is how
concurrent-transition races (e.g. two reviewers finalizing at once) are
guarded against without a long-held row lock (see Phase 2 spec Section 11).
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, Integer, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import ClinicalDocumentStatus, ClinicalDocumentType

_type_type = Enum(
    ClinicalDocumentType,
    name="clinical_document_type",
    native_enum=False,
    length=30,
    create_constraint=True,
    values_callable=lambda enum_cls: [member.value for member in enum_cls],
)

_status_type = Enum(
    ClinicalDocumentStatus,
    name="clinical_document_status",
    native_enum=False,
    length=20,
    create_constraint=True,
    values_callable=lambda enum_cls: [member.value for member in enum_cls],
)


class ClinicalDocument(Base):
    """A manually-authored clinical document tied to one encounter."""

    __tablename__ = "clinical_documents"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    encounter_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("encounters.id"), nullable=False, index=True
    )
    document_type: Mapped[ClinicalDocumentType] = mapped_column(_type_type, nullable=False)
    status: Mapped[ClinicalDocumentStatus] = mapped_column(
        _status_type, nullable=False, default=ClinicalDocumentStatus.DRAFTED
    )
    content: Mapped[str] = mapped_column(String, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    rejection_reason: Mapped[str | None] = mapped_column(String(2000), nullable=True)

    authored_by_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True
    )
    reviewed_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=True, index=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid only
        return f"ClinicalDocument(id={self.id!r}, status={self.status!r}, version={self.version!r})"
