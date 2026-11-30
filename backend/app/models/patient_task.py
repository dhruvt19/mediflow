"""Patient task created by the workflow action engine.

Phase 8 does not implement a task-management product. Rows are created
open, tied to one action execution, and read under encounter assignment
scoping. There is no complete/cancel API in this phase.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import PatientTaskStatus

_status_type = Enum(
    PatientTaskStatus,
    name="patient_task_status",
    native_enum=False,
    length=20,
    create_constraint=True,
    values_callable=lambda enum_cls: [member.value for member in enum_cls],
)


class PatientTask(Base):
    """A single open task for a patient, produced by one action execution."""

    __tablename__ = "patient_tasks"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("patients.id"), nullable=False, index=True
    )
    encounter_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("encounters.id"), nullable=False, index=True
    )
    workflow_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    action_execution_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "workflow_action_executions.id",
            name="fk_patient_tasks_action_execution_id",
        ),
        nullable=False,
        unique=True,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(String(4000), nullable=False)
    status: Mapped[PatientTaskStatus] = mapped_column(
        _status_type, nullable=False, default=PatientTaskStatus.OPEN
    )
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True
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
        return f"PatientTask(id={self.id!r}, status={self.status!r})"
