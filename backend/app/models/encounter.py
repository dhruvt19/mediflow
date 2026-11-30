"""Encounter persistence model.

An encounter is a distinct patient visit. It is the scoping anchor for the
rest of the clinical workflow (intake, clinical documents): a doctor may
only access/act on an encounter's descendants if they are the encounter's
``assigned_doctor`` (confirmed Phase 2 decision — see Section 8 of the
Phase 2 spec: access is scoped by role AND by active-encounter assignment).
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import EncounterStatus

_status_type = Enum(
    EncounterStatus,
    name="encounter_status",
    native_enum=False,
    length=20,
    create_constraint=True,
    values_callable=lambda enum_cls: [member.value for member in enum_cls],
)


class Encounter(Base):
    """A single patient visit, owned by exactly one assigned doctor."""

    __tablename__ = "encounters"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("patients.id"), nullable=False, index=True
    )
    assigned_doctor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True
    )
    created_by_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True
    )
    status: Mapped[EncounterStatus] = mapped_column(
        _status_type, nullable=False, default=EncounterStatus.SCHEDULED
    )
    reason: Mapped[str] = mapped_column(String(1000), nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    patient = relationship("Patient", lazy="raise")

    def __repr__(self) -> str:  # pragma: no cover - debugging aid only
        return f"Encounter(id={self.id!r}, status={self.status!r})"
