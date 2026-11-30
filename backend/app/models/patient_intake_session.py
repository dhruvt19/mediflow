"""Patient intake session persistence model (Phase 11A).

One row per intake interview. The row holds the explicit progressive-
questioning state as JSONB alongside its relational anchors, so the interview
is resumable across requests and survives an interrupted session. Clinical
output of a completed interview is written to the existing ``IntakeRecord`` /
``Patient`` models; this table is workflow state, not a second clinical record.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Enum, ForeignKey, Integer, String, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import PatientIntakeSessionStatus

_status_type = Enum(
    PatientIntakeSessionStatus,
    name="patient_intake_session_status",
    native_enum=False,
    length=30,
    create_constraint=True,
    values_callable=lambda enum_cls: [member.value for member in enum_cls],
)


class PatientIntakeSession(Base):
    """Explicit, persisted state of one appointment/intake interview."""

    __tablename__ = "patient_intake_sessions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    #: Null until identity resolution completes (a new-patient flow creates the
    #: patient at completion).
    patient_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("patients.id"), nullable=True, index=True
    )
    encounter_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("encounters.id"), nullable=True, index=True
    )
    status: Mapped[PatientIntakeSessionStatus] = mapped_column(
        _status_type, nullable=False, default=PatientIntakeSessionStatus.IDENTIFYING
    )
    #: Optimistic-concurrency token (Phase 11A hardening, P1-5), mirroring
    #: ``ClinicalDocument.version``. Every state mutation is written as
    #: ``UPDATE ... WHERE id = :id AND version = :expected`` and the caller must
    #: treat "0 rows updated" as a 409 Conflict rather than silently overwriting
    #: another request's state.
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    #: Known/missing information, questions asked, answers and the current
    #: question. Never conversational memory: always this structure.
    state: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_by_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True
    )
    correlation_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)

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
        return f"PatientIntakeSession(id={self.id!r}, status={self.status!r})"
