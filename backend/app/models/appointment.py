"""Appointment persistence model.

Double-booking the same doctor for overlapping time windows is prevented at
the database level with a PostgreSQL ``EXCLUDE USING gist`` constraint
(requires the ``btree_gist`` extension, enabled in the appointments
migration). This is race-safe under concurrent requests by construction —
two concurrent inserts that would overlap cannot both succeed, regardless
of any check the application performs first (see Phase 2 spec Section 13).
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DDL, DateTime, Enum, ForeignKey, String, Uuid, event, func, text
from sqlalchemy.dialects.postgresql import ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import AppointmentStatus

# The EXCLUDE USING gist constraint below needs an equality operator class
# for `uuid` on GiST, which only becomes available once `btree_gist` is
# enabled. This mirrors the `CREATE EXTENSION` statement in the
# appointments Alembic migration; it is duplicated here (rather than
# shared) so that `Base.metadata.create_all` — used by the test suite's
# schema-setup fixture instead of running real Alembic migrations — also
# has the extension available before creating this table.
_ENABLE_BTREE_GIST = DDL("CREATE EXTENSION IF NOT EXISTS btree_gist")

_status_type = Enum(
    AppointmentStatus,
    name="appointment_status",
    native_enum=False,
    length=20,
    create_constraint=True,
    values_callable=lambda enum_cls: [member.value for member in enum_cls],
)


class Appointment(Base):
    """A scheduled appointment between a patient and a doctor."""

    __tablename__ = "appointments"
    __table_args__ = (
        ExcludeConstraint(
            (text("doctor_id"), "="),
            (text("tstzrange(scheduled_start, scheduled_end)"), "&&"),
            where=text("status = 'scheduled'"),
            using="gist",
            name="ex_appointments_doctor_time_overlap",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("patients.id"), nullable=False, index=True
    )
    doctor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True
    )
    encounter_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("encounters.id"), nullable=True, index=True
    )
    scheduled_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    scheduled_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[AppointmentStatus] = mapped_column(
        _status_type, nullable=False, default=AppointmentStatus.SCHEDULED
    )
    reason: Mapped[str] = mapped_column(String(1000), nullable=False)
    created_by_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True
    )
    # Set only when the workflow action engine creates the row. Null for
    # appointments created through the existing scheduling API. Unique so
    # one action execution can own at most one appointment.
    action_execution_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "workflow_action_executions.id",
            name="fk_appointments_action_execution_id",
        ),
        nullable=True,
        unique=True,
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
        return f"Appointment(id={self.id!r}, doctor_id={self.doctor_id!r}, status={self.status!r})"


event.listen(Base.metadata, "before_create", _ENABLE_BTREE_GIST)
