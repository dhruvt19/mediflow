"""Durable physical-deletion job for a removed attachment (Stage 3, finding A10).

Created in the *same* transaction that deletes the ``patient_files`` row and
writes the ``patient_file.deleted`` audit event, so the three commit or roll
back together. The stored bytes are removed only afterwards, by processing a
committed job; a failed request therefore can never destroy bytes that a
surviving row still describes.

Jobs are never deleted: their state, attempts, last error and completion time
are the evidence of what happened to the bytes. See
``docs/stage-3/ATTACHMENT_STORAGE_PROTOCOL.md``.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import PatientFileDeletionState

_state_type = Enum(
    PatientFileDeletionState,
    name="patient_file_deletion_state",
    native_enum=False,
    length=20,
    create_constraint=True,
    values_callable=lambda enum_cls: [member.value for member in enum_cls],
)


class PatientFileDeletion(Base):
    """Tombstone plus outbox job for one stored attachment object."""

    __tablename__ = "patient_file_deletions"
    __table_args__ = (
        Index("ix_patient_file_deletions_state_created_at", "state", "created_at"),
        CheckConstraint("attempts >= 0", name="attempts_nonnegative"),
        CheckConstraint("size_bytes >= 0", name="size_bytes_nonnegative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    #: The removed catalogue row's id. Not a foreign key: that row is gone.
    patient_file_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("patients.id"), nullable=False, index=True
    )
    #: The object to remove. Unique: one stored object gets one job.
    stored_filename: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    #: The administrator whose authorized request created the job.
    requested_by_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    state: Mapped[PatientFileDeletionState] = mapped_column(_state_type, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    #: Short, non-sensitive failure code from the latest attempt.
    last_error: Mapped[str | None] = mapped_column(String(100), nullable=True)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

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
        return f"PatientFileDeletion(id={self.id!r}, state={self.state!r})"
