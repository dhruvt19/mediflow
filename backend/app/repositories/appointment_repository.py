"""Data-access operations for the ``Appointment`` entity.

Overlap prevention has two layers, deliberately:
  1. ``find_overlapping`` — a pre-check used by the service layer to fail
     fast with a friendly error *before* attempting the insert.
  2. The ``EXCLUDE USING gist`` DB constraint on the ``appointments`` table
     (see the model/migration) — the actual race-safe guarantee. Two
     concurrent requests that both pass step 1 can still only have one of
     them succeed at INSERT time; the loser gets an ``IntegrityError`` that
     the service layer maps to ``AppointmentOverlapError`` (409).
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.appointment import Appointment
from app.models.enums import AppointmentStatus


class AppointmentRepository:
    """Repository for ``Appointment`` persistence operations."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def lock_for_update(self, appointment_id: uuid.UUID) -> Appointment | None:
        """Re-read the row under ``SELECT ... FOR UPDATE`` (AUD-050 / BE-16).

        Concurrent status changes serialize on the lock, and the second one
        sees the first's result, so two conflicting transitions (e.g. complete
        and cancel) can never both succeed. ``populate_existing`` refreshes an
        instance already in the session instead of returning stale state.
        """

        statement = (
            select(Appointment)
            .where(Appointment.id == appointment_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return self._session.execute(statement).scalar_one_or_none()

    def get_by_id(self, appointment_id: uuid.UUID) -> Appointment | None:
        return self._session.get(Appointment, appointment_id)

    def get_by_action_execution_id(self, action_execution_id: uuid.UUID) -> Appointment | None:
        statement = select(Appointment).where(
            Appointment.action_execution_id == action_execution_id
        )
        return self._session.execute(statement).scalars().first()

    def link_action_execution(
        self, appointment: Appointment, action_execution_id: uuid.UUID
    ) -> None:
        """Attach a newly created appointment to the execution that owns it.

        Refuses to overwrite a link that is already set.
        """

        if appointment.action_execution_id is not None:
            raise ValueError("appointment is already linked to an action execution")
        appointment.action_execution_id = action_execution_id
        self._session.add(appointment)
        self._session.flush()

    def find_overlapping(
        self,
        *,
        doctor_id: uuid.UUID,
        scheduled_start: datetime,
        scheduled_end: datetime,
        exclude_appointment_id: uuid.UUID | None = None,
    ) -> Appointment | None:
        statement = select(Appointment).where(
            Appointment.doctor_id == doctor_id,
            Appointment.status == AppointmentStatus.SCHEDULED,
            Appointment.scheduled_start < scheduled_end,
            Appointment.scheduled_end > scheduled_start,
        )
        if exclude_appointment_id is not None:
            statement = statement.where(Appointment.id != exclude_appointment_id)
        return self._session.execute(statement).scalars().first()

    def create(
        self,
        *,
        patient_id: uuid.UUID,
        doctor_id: uuid.UUID,
        encounter_id: uuid.UUID | None,
        scheduled_start: datetime,
        scheduled_end: datetime,
        reason: str,
        created_by_id: uuid.UUID,
    ) -> Appointment:
        appointment = Appointment(
            patient_id=patient_id,
            doctor_id=doctor_id,
            encounter_id=encounter_id,
            scheduled_start=scheduled_start,
            scheduled_end=scheduled_end,
            reason=reason,
            created_by_id=created_by_id,
            status=AppointmentStatus.SCHEDULED,
        )
        self._session.add(appointment)
        self._session.flush()
        self._session.refresh(appointment)
        return appointment

    def update_status(self, appointment: Appointment, status: AppointmentStatus) -> Appointment:
        appointment.status = status
        self._session.add(appointment)
        self._session.flush()
        self._session.refresh(appointment)
        return appointment

    def exists_appointment_for_patient(
        self, *, patient_id: uuid.UUID, doctor_id: uuid.UUID
    ) -> bool:
        """True when this doctor has a documented appointment with the patient.

        Used as an authorization basis alongside
        ``EncounterRepository.exists_assigned_encounter``: an appointment is a
        documented care relationship, so the doctor booked to see a patient may
        read that patient's history for the visit being prepared.
        """

        statement = (
            select(func.count())
            .select_from(Appointment)
            .where(
                Appointment.patient_id == patient_id,
                Appointment.doctor_id == doctor_id,
                Appointment.status != AppointmentStatus.CANCELLED,
            )
        )
        return bool(self._session.execute(statement).scalar_one())

    def list_for_encounter(self, encounter_id: uuid.UUID, *, limit: int) -> list[Appointment]:
        """Appointments whose ``encounter_id`` is exactly this encounter.

        Patient-level rows with ``encounter_id IS NULL`` are excluded.
        Ordering is deterministic: ``scheduled_start ASC, id ASC``.
        """

        statement = (
            select(Appointment)
            .where(Appointment.encounter_id == encounter_id)
            .order_by(Appointment.scheduled_start.asc(), Appointment.id.asc())
            .limit(limit)
        )
        return list(self._session.execute(statement).scalars().all())

    def list_paginated(
        self,
        *,
        limit: int,
        offset: int,
        doctor_id: uuid.UUID | None = None,
        patient_id: uuid.UUID | None = None,
    ) -> tuple[list[Appointment], int]:
        statement = select(Appointment)
        count_statement = select(func.count()).select_from(Appointment)

        if doctor_id is not None:
            statement = statement.where(Appointment.doctor_id == doctor_id)
            count_statement = count_statement.where(Appointment.doctor_id == doctor_id)
        if patient_id is not None:
            statement = statement.where(Appointment.patient_id == patient_id)
            count_statement = count_statement.where(Appointment.patient_id == patient_id)

        total = self._session.execute(count_statement).scalar_one()
        statement = statement.order_by(Appointment.scheduled_start).limit(limit).offset(offset)
        items = list(self._session.execute(statement).scalars().all())
        return items, total
