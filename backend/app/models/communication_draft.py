"""Patient communication draft created by the workflow action engine.

Drafts are stored text. Nothing in this model, or in the handler that
writes it, delivers email, SMS, or any other message.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import CommunicationDraftStatus, CommunicationDraftType

_type_type = Enum(
    CommunicationDraftType,
    name="communication_draft_type",
    native_enum=False,
    length=40,
    create_constraint=True,
    values_callable=lambda enum_cls: [member.value for member in enum_cls],
)

_status_type = Enum(
    CommunicationDraftStatus,
    name="communication_draft_status",
    native_enum=False,
    length=20,
    create_constraint=True,
    values_callable=lambda enum_cls: [member.value for member in enum_cls],
)


class CommunicationDraft(Base):
    """One unsent draft produced by one action execution."""

    __tablename__ = "communication_drafts"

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
            name="fk_communication_drafts_action_execution_id",
        ),
        nullable=False,
        unique=True,
    )
    communication_type: Mapped[CommunicationDraftType] = mapped_column(_type_type, nullable=False)
    subject: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(String(8000), nullable=False)
    status: Mapped[CommunicationDraftStatus] = mapped_column(
        _status_type, nullable=False, default=CommunicationDraftStatus.DRAFT
    )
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
        return f"CommunicationDraft(id={self.id!r}, status={self.status!r})"
