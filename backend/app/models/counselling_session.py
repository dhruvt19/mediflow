"""Counselling session persistence model.

One row is one counselling conversation delivered to a patient — medication
teaching, lifestyle advice, disease education, discharge instructions — and
what was observed about the patient's understanding at the end of it.

This is a **history**, so it is recorded as a dated, attributable event rather
than a task or a status. Three properties are deliberate:

* ``understanding`` records what the counsellor *observed*. MediFlow never
  derives or infers a patient's level of understanding from anything else in
  the record (see ``app.models.enums.CounsellingOutcome``).
* The session carries its own ``counsellor_id`` and ``recorded_by_id``. They are
  frequently the same person but are not required to be: a scribe or an admin
  can record a session a clinician delivered.
* ``follow_up_required`` is an explicit human flag, not a derived one. Nothing
  in the system schedules the follow-up automatically.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import CounsellingCategory, CounsellingFormat, CounsellingOutcome

_category_type = Enum(
    CounsellingCategory,
    name="counselling_category",
    native_enum=False,
    length=30,
    create_constraint=True,
    values_callable=lambda enum_cls: [member.value for member in enum_cls],
)

_format_type = Enum(
    CounsellingFormat,
    name="counselling_format",
    native_enum=False,
    length=20,
    create_constraint=True,
    values_callable=lambda enum_cls: [member.value for member in enum_cls],
)

_outcome_type = Enum(
    CounsellingOutcome,
    name="counselling_outcome",
    native_enum=False,
    length=30,
    create_constraint=True,
    values_callable=lambda enum_cls: [member.value for member in enum_cls],
)


class CounsellingSession(Base):
    """One counselling conversation on a patient's record."""

    __tablename__ = "counselling_sessions"
    __table_args__ = (
        CheckConstraint("duration_minutes > 0", name="counselling_sessions_duration_positive"),
        # The history view is "all counselling for this patient, newest
        # first"; it must not sort the whole table to answer that.
        Index("ix_counselling_sessions_patient_id_session_date", "patient_id", "session_date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)

    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("patients.id"), nullable=False, index=True
    )
    #: The encounter the counselling happened in, when it happened during one.
    #: Null for counselling delivered outside any encounter (e.g. a telephone
    #: follow-up between visits).
    encounter_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("encounters.id"), nullable=True, index=True
    )

    #: Short headline, e.g. "Metformin administration and hypoglycaemia".
    topic: Mapped[str] = mapped_column(String(255), nullable=False)
    category: Mapped[CounsellingCategory] = mapped_column(_category_type, nullable=False)
    format: Mapped[CounsellingFormat] = mapped_column(_format_type, nullable=False)

    #: When the conversation happened. Distinct from ``created_at`` (when the
    #: row was written), because sessions are frequently recorded afterwards.
    session_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    #: Actual length of the conversation, if the counsellor recorded it.
    duration_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)

    counsellor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True
    )

    #: What was discussed and taught. The substance of the record.
    summary: Mapped[str] = mapped_column(String(4000), nullable=False)
    understanding: Mapped[CounsellingOutcome] = mapped_column(_outcome_type, nullable=False)
    #: Leaflets, links, devices, or samples handed over — as recorded.
    materials_provided: Mapped[str | None] = mapped_column(String(1000), nullable=True)

    follow_up_required: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    follow_up_notes: Mapped[str | None] = mapped_column(String(2000), nullable=True)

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
        return (
            f"CounsellingSession(id={self.id!r}, topic={self.topic!r}, "
            f"category={self.category!r})"
        )
