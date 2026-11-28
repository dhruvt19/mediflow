"""Durable record of one workflow action attempt.

The unique constraint on ``(workflow_id, action_type, idempotency_key)``
is the database guarantee that the same logical action is recorded once.
``idempotency_key`` is a hash of the canonical parameters, not a timestamp
and not a client-chosen token. See ``app.workflow_actions.identity``.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Enum, ForeignKey, String, UniqueConstraint, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import WorkflowActionStatus, WorkflowActionType

_type_type = Enum(
    WorkflowActionType,
    name="workflow_action_type",
    native_enum=False,
    length=64,
    create_constraint=True,
    values_callable=lambda enum_cls: [member.value for member in enum_cls],
)

_status_type = Enum(
    WorkflowActionStatus,
    name="workflow_action_status",
    native_enum=False,
    length=20,
    create_constraint=True,
    values_callable=lambda enum_cls: [member.value for member in enum_cls],
)


class WorkflowActionExecution(Base):
    """One attempt to run a deterministic action for a workflow."""

    __tablename__ = "workflow_action_executions"
    __table_args__ = (
        UniqueConstraint(
            "workflow_id",
            "action_type",
            "idempotency_key",
            name="uq_workflow_action_executions_logical_action",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workflow_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    encounter_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("encounters.id"), nullable=False, index=True
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("patients.id"), nullable=False, index=True
    )
    action_type: Mapped[WorkflowActionType] = mapped_column(_type_type, nullable=False)
    status: Mapped[WorkflowActionStatus] = mapped_column(_status_type, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(64), nullable=False)
    input_metadata: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    result_metadata: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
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
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    def __repr__(self) -> str:  # pragma: no cover - debugging aid only
        return (
            f"WorkflowActionExecution(id={self.id!r}, action_type={self.action_type!r}, "
            f"status={self.status!r})"
        )
