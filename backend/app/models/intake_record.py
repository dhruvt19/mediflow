"""Manual intake record persistence model.

Phase 2 intake is entered manually by an authorized user — there is no
OCR/NLP/LLM extraction. ``structured_fields`` holds the manually-entered
structured data (chief complaint, vitals, allergies, medications, etc.) as
JSON, matching the ``IntakeRecord`` entity in the MediFlow data model.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Enum, ForeignKey, Integer, Uuid, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import IntakeValidationStatus

_validation_status_type = Enum(
    IntakeValidationStatus,
    name="intake_validation_status",
    native_enum=False,
    length=20,
    create_constraint=True,
    values_callable=lambda enum_cls: [member.value for member in enum_cls],
)


class IntakeRecord(Base):
    """Manually-entered structured intake data for one encounter."""

    __tablename__ = "intake_records"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    encounter_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("encounters.id"), nullable=False, index=True
    )
    structured_fields: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    validation_status: Mapped[IntakeValidationStatus] = mapped_column(
        _validation_status_type, nullable=False
    )
    recorded_by_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    #: Optimistic-concurrency version (AUD-050): edits must name the version
    #: they were made against, and every UPDATE is ``WHERE version = :read``.
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    __mapper_args__ = {"version_id_col": version}

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid only
        return f"IntakeRecord(id={self.id!r}, encounter_id={self.encounter_id!r})"
