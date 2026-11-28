"""Data-access operations for the ``Encounter`` entity.

Doctor access scoping (confirmed Phase 2 decision, Section 8): a doctor may
only retrieve/act on an encounter where they are ``assigned_doctor_id``.
This is enforced here, at the query level, rather than by filtering results
after the fact — so an unassigned doctor's request looks identical to a
request for a nonexistent encounter (``None`` either way).
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models.encounter import Encounter
from app.models.enums import EncounterStatus


class EncounterRepository:
    """Repository for ``Encounter`` persistence operations."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def lock_for_update(self, encounter_id: uuid.UUID) -> Encounter | None:
        """Re-read the row under ``SELECT ... FOR UPDATE`` (AUD-050 / BE-16).

        Concurrent status changes serialize on the lock, and the second one
        sees the first's result, so two conflicting transitions (e.g. complete
        and cancel) can never both succeed. ``populate_existing`` refreshes an
        instance already in the session instead of returning stale state.
        """

        statement = (
            select(Encounter)
            .where(Encounter.id == encounter_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return self._session.execute(statement).scalar_one_or_none()

    def get_by_id(self, encounter_id: uuid.UUID) -> Encounter | None:
        """Unscoped lookup — callers must apply their own authorization
        (used by admin-level service methods only)."""

        return self._session.get(Encounter, encounter_id)

    def get_by_id_for_doctor(
        self, encounter_id: uuid.UUID, doctor_id: uuid.UUID
    ) -> Encounter | None:
        """Scoped lookup: returns ``None`` both when the encounter does not
        exist and when it exists but is not assigned to this doctor."""

        statement = select(Encounter).where(
            Encounter.id == encounter_id, Encounter.assigned_doctor_id == doctor_id
        )
        return self._session.execute(statement).scalar_one_or_none()

    def exists_assigned_encounter(self, *, patient_id: uuid.UUID, doctor_id: uuid.UUID) -> bool:
        """Whether this doctor has at least one encounter with this
        patient — used to scope doctor read access to ``Patient`` records."""

        statement = select(Encounter.id).where(
            Encounter.patient_id == patient_id, Encounter.assigned_doctor_id == doctor_id
        )
        return self._session.execute(statement).first() is not None

    def create(
        self,
        *,
        patient_id: uuid.UUID,
        assigned_doctor_id: uuid.UUID,
        created_by_id: uuid.UUID,
        reason: str,
    ) -> Encounter:
        encounter = Encounter(
            patient_id=patient_id,
            assigned_doctor_id=assigned_doctor_id,
            created_by_id=created_by_id,
            reason=reason,
            status=EncounterStatus.SCHEDULED,
        )
        self._session.add(encounter)
        self._session.flush()
        self._session.refresh(encounter)
        return encounter

    def update_status(self, encounter: Encounter, status: EncounterStatus) -> Encounter:
        encounter.status = status
        self._session.add(encounter)
        self._session.flush()
        self._session.refresh(encounter)
        return encounter

    def list_paginated(
        self,
        *,
        limit: int,
        offset: int,
        patient_id: uuid.UUID | None = None,
        doctor_id: uuid.UUID | None = None,
        status: EncounterStatus | None = None,
    ) -> tuple[list[Encounter], int]:
        statement = select(Encounter).options(joinedload(Encounter.patient))
        count_statement = select(func.count()).select_from(Encounter)

        if patient_id is not None:
            statement = statement.where(Encounter.patient_id == patient_id)
            count_statement = count_statement.where(Encounter.patient_id == patient_id)
        if doctor_id is not None:
            statement = statement.where(Encounter.assigned_doctor_id == doctor_id)
            count_statement = count_statement.where(Encounter.assigned_doctor_id == doctor_id)
        if status is not None:
            statement = statement.where(Encounter.status == status)
            count_statement = count_statement.where(Encounter.status == status)

        total = self._session.execute(count_statement).scalar_one()
        statement = statement.order_by(Encounter.created_at.desc()).limit(limit).offset(offset)
        items = list(self._session.execute(statement).scalars().all())
        return items, total

    def list_for_patient(
        self,
        *,
        patient_id: uuid.UUID,
        doctor_id: uuid.UUID | None,
        status: EncounterStatus | None,
        created_from: datetime | None,
        created_to: datetime | None,
        limit: int,
    ) -> list[Encounter]:
        """Bounded, deterministic encounter list for one patient.

        ``created_from`` is inclusive and ``created_to`` is exclusive.
        Ordering is ``created_at DESC, id DESC``. ``doctor_id`` is applied
        in the query when the caller is a doctor; admins pass ``None``.
        """

        statement = select(Encounter).where(Encounter.patient_id == patient_id)
        if doctor_id is not None:
            statement = statement.where(Encounter.assigned_doctor_id == doctor_id)
        if status is not None:
            statement = statement.where(Encounter.status == status)
        if created_from is not None:
            statement = statement.where(Encounter.created_at >= created_from)
        if created_to is not None:
            statement = statement.where(Encounter.created_at < created_to)
        statement = statement.order_by(Encounter.created_at.desc(), Encounter.id.desc()).limit(
            limit
        )
        return list(self._session.execute(statement).scalars().all())
