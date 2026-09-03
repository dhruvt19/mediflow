"""Appointment scheduling business logic.

Double-booking prevention (Phase 2 spec Section 13) is layered:
  1. Basic input validation (end after start, no zero-duration) here.
  2. An application-level overlap pre-check (``find_overlapping``) for a
     fast, friendly error.
  3. The DB-level ``EXCLUDE USING gist`` constraint on ``appointments``
     (see the model/migration) is the actual race-safe guarantee — a
     concurrent duplicate booking that slips past step 2 is still rejected
     by PostgreSQL at INSERT time, surfaced here as ``IntegrityError`` and
     translated to ``AppointmentOverlapError`` (409).
"""

from __future__ import annotations

import uuid

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import (
    AppointmentNotFoundError,
    AppointmentOverlapError,
    InvalidEncounterReferenceError,
    InvalidSchedulingDataError,
    InvalidStateTransitionError,
    PatientNotFoundError,
)
from app.models.appointment import Appointment
from app.models.enums import AppointmentStatus, AuditAction, UserRole
from app.models.user import User
from app.repositories.appointment_repository import AppointmentRepository
from app.repositories.patient_repository import PatientRepository
from app.repositories.user_repository import UserRepository
from app.schemas.appointment import AppointmentCreate
from app.services.audit_service import AuditService

_ALLOWED_TRANSITIONS: dict[AppointmentStatus, set[AppointmentStatus]] = {
    AppointmentStatus.SCHEDULED: {AppointmentStatus.COMPLETED, AppointmentStatus.CANCELLED},
    AppointmentStatus.COMPLETED: set(),
    AppointmentStatus.CANCELLED: set(),
}


class AppointmentService:
    """Use cases for creating, retrieving, and cancelling appointments.

    NOTE ON TRANSACTION BOUNDARIES: mutating methods do NOT call
    ``session.commit()`` themselves (except the deliberate ``rollback()``
    used to recover from a lost overlap race, below) — see
    ``PatientService`` docstring for why (Phase 2 spec Sections 15 and 18).
    """

    def __init__(self, session: Session) -> None:
        self._session = session
        self._appointments = AppointmentRepository(session)
        self._patients = PatientRepository(session)
        self._users = UserRepository(session)
        self._audit = AuditService(session)

    def create_appointment(self, payload: AppointmentCreate, *, current_user: User) -> Appointment:
        if payload.scheduled_end <= payload.scheduled_start:
            raise InvalidSchedulingDataError("scheduled_end must be after scheduled_start.")

        patient = self._patients.get_by_id(payload.patient_id)
        if patient is None:
            raise PatientNotFoundError()

        doctor = self._users.get_by_id(payload.doctor_id)
        if doctor is None or doctor.role is not UserRole.DOCTOR or not doctor.is_active:
            raise InvalidEncounterReferenceError(
                "doctor_id must reference an active user with the doctor role."
            )

        conflict = self._appointments.find_overlapping(
            doctor_id=payload.doctor_id,
            scheduled_start=payload.scheduled_start,
            scheduled_end=payload.scheduled_end,
        )
        if conflict is not None:
            raise AppointmentOverlapError()

        try:
            appointment = self._appointments.create(
                patient_id=payload.patient_id,
                doctor_id=payload.doctor_id,
                encounter_id=payload.encounter_id,
                scheduled_start=payload.scheduled_start,
                scheduled_end=payload.scheduled_end,
                reason=payload.reason,
                created_by_id=current_user.id,
            )
        except IntegrityError as exc:
            # The application-level pre-check above lost a race to a
            # concurrent request; the DB-level EXCLUDE constraint is what
            # actually caught it here.
            self._session.rollback()
            raise AppointmentOverlapError() from exc

        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.APPOINTMENT_CREATED.value,
            entity_type="appointment",
            entity_id=appointment.id,
            metadata={"doctor_id": str(doctor.id), "patient_id": str(patient.id)},
        )
        return appointment

    def get_appointment(self, appointment_id: uuid.UUID, *, current_user: User) -> Appointment:
        appointment = self._appointments.get_by_id(appointment_id)
        if appointment is None:
            raise AppointmentNotFoundError()

        if current_user.role is UserRole.DOCTOR and appointment.doctor_id != current_user.id:
            # Same shape as "does not exist" (Section 19 decision).
            raise AppointmentNotFoundError()

        return appointment

    def transition_status(
        self, appointment_id: uuid.UUID, new_status: AppointmentStatus, *, current_user: User
    ) -> Appointment:
        appointment = self.get_appointment(appointment_id, current_user=current_user)

        allowed = _ALLOWED_TRANSITIONS.get(appointment.status, set())
        if new_status not in allowed:
            raise InvalidStateTransitionError(
                f"Cannot transition appointment from '{appointment.status.value}' to "
                f"'{new_status.value}'."
            )

        updated = self._appointments.update_status(appointment, new_status)
        action = (
            AuditAction.APPOINTMENT_CANCELLED
            if new_status is AppointmentStatus.CANCELLED
            else AuditAction.APPOINTMENT_COMPLETED
        )
        self._audit.record(
            actor_id=current_user.id,
            action=action.value,
            entity_type="appointment",
            entity_id=appointment.id,
            metadata={"to": new_status.value},
        )
        return updated

    def list_appointments(
        self,
        *,
        limit: int,
        offset: int,
        current_user: User,
        doctor_id: uuid.UUID | None = None,
        patient_id: uuid.UUID | None = None,
    ) -> tuple[list[Appointment], int]:
        effective_doctor_id = current_user.id if current_user.role is UserRole.DOCTOR else doctor_id
        return self._appointments.list_paginated(
            limit=limit, offset=offset, doctor_id=effective_doctor_id, patient_id=patient_id
        )
