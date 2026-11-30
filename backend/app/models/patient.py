"""Patient persistence model.

Patients carry only the demographic/contact information required by the
Phase 2 workflow — no clinical/medical fields belong here (those live on
``IntakeRecord``/``ClinicalDocument``).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Integer, String, Uuid, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Patient(Base):
    """A patient known to the MediFlow system."""

    __tablename__ = "patients"

    # NOTE ON IDENTITY UNIQUENESS (Phase 11A): there is deliberately no hard
    # UNIQUE constraint on (last_name, date_of_birth, phone_number). Those
    # columns are unnormalised free text, so such a constraint would catch only
    # byte-identical repeats while missing the formatting/case variants the
    # matcher does catch - and it would hard-block registration of a genuinely
    # distinct person who shares a name, date of birth and household phone.
    # Duplicate-patient avoidance is enforced by
    # ``app.services.patient_matching_service`` (typed
    # ``DuplicatePatientError``, an actionable 409) together with the
    # idempotency layer for retried requests.

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    first_name: Mapped[str] = mapped_column(String(255), nullable=False)
    last_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    date_of_birth: Mapped[date] = mapped_column(Date, nullable=False)
    sex: Mapped[str] = mapped_column(String(20), nullable=False)
    phone_number: Mapped[str] = mapped_column(String(30), nullable=False)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    address: Mapped[str | None] = mapped_column(String(500), nullable=True)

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
        return f"Patient(id={self.id!r}, last_name={self.last_name!r})"
