"""Medication record persistence model.

A patient's medication history is a first-class, *structured* clinical record
rather than a free-text note. Before this model existed, "medications" lived
only as an unstructured ``current_medications`` string on an
``IntakeRecord.structured_fields`` blob: it could not be searched, could not
carry its own start/stop dates, and could not say which medication a given
assertion was about.

This model closes that gap. It is a **record of what has been asserted about a
patient's medications over time** — not a prescribing/ordering surface. MediFlow
never prescribes, so there is no order state machine, no dispensing, and no
dose-checking here; see ``app.models.enums.MedicationStatus`` for the (deliberately
small) lifecycle.

Every row is append-only in spirit: changing a medication is a new assertion on
the same line with an updated status and dates, so the history stays readable as
one medication rather than a pile of disconnected rows.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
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
from app.models.enums import MedicationStatus

_status_type = Enum(
    MedicationStatus,
    name="medication_status",
    native_enum=False,
    length=20,
    create_constraint=True,
    values_callable=lambda enum_cls: [member.value for member in enum_cls],
)


class MedicationRecord(Base):
    """One asserted medication in a patient's medication history."""

    __tablename__ = "medication_records"
    __table_args__ = (
        # A course cannot end before it begins. Both dates are optional (a
        # history entry frequently has no recorded start date), so the check
        # only fires when *both* are present.
        CheckConstraint(
            "end_date IS NULL OR start_date IS NULL OR end_date >= start_date",
            name="medication_records_date_range",
        ),
        # The chart view is "all active medications for this patient"; that
        # predicate must not scan every historical entry.
        Index("ix_medication_records_patient_id_status", "patient_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)

    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("patients.id"), nullable=False, index=True
    )
    #: Set when the entry was recorded during a specific encounter. Null for a
    #: history entry added outside any encounter (e.g. a reconciliation done
    #: ahead of a visit).
    encounter_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("encounters.id"), nullable=True, index=True
    )

    #: Medication name as recorded. Free text on purpose: MediFlow does not
    #: bind to a drug vocabulary, and inventing one would silently reject real
    #: prescriptions written against a local formulary.
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    #: Strength, e.g. "10 mg". Separate from ``dose`` because "10 mg" and
    #: "one tablet twice daily" are different facts with different lifecycles.
    strength: Mapped[str | None] = mapped_column(String(100), nullable=True)
    #: Dose as recorded, e.g. "1 tablet", "5 mL".
    dose: Mapped[str | None] = mapped_column(String(255), nullable=True)
    #: Route as recorded, e.g. "oral", "topical".
    route: Mapped[str | None] = mapped_column(String(50), nullable=True)
    #: Frequency as recorded, e.g. "twice daily", "every 8 hours as needed".
    frequency: Mapped[str | None] = mapped_column(String(100), nullable=True)
    #: Why the patient takes it, as recorded.
    indication: Mapped[str | None] = mapped_column(String(500), nullable=True)

    status: Mapped[MedicationStatus] = mapped_column(
        _status_type, nullable=False, default=MedicationStatus.ACTIVE
    )
    #: When the medication was started, if the source recorded it. Never
    #: invented to make the entry look complete.
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    #: When it was stopped/finished, if known. Null for an ongoing medication.
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)

    #: The clinician the record attributes the medication to, if known. This is
    #: an attribution, not a foreign-key assertion that the user prescribed it.
    prescribed_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=True, index=True
    )
    notes: Mapped[str | None] = mapped_column(String(2000), nullable=True)

    created_by_id: Mapped[uuid.UUID] = mapped_column(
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
        return f"MedicationRecord(id={self.id!r}, name={self.name!r}, status={self.status!r})"
