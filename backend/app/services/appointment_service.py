"""Appointment scheduling business logic.

Double-booking prevention (Phase 2 spec Section 13) is layered:
  1. Basic input validation (end after start, no zero-duration) here.
  2. An application-level overlap pre-check (``find_overlapping``) for a
     fast, friendly error.
  3. The DB-level ``EXCLUDE USING gist`` constraint
     ``ex_appointments_doctor_time_overlap`` is the race-safe guarantee.
     Only that constraint's ``IntegrityError`` (SQLSTATE 23P01 plus the
     constraint name) becomes ``AppointmentOverlapError``. Any other
     integrity error stays a database-constraint failure. Deadlock,
     serialization failure, and an already-aborted transaction roll the
     session back and become ``TransactionRetryableError``.
"""

from __future__ import annotations

import uuid

from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import (
    AppointmentNotFoundError,
    AppointmentOverlapError,
    DatabaseConstraintError,
    InvalidEncounterReferenceError,
    InvalidSchedulingDataError,
    InvalidStateTransitionError,
    PatientNotFoundError,
    TransactionRetryableError,
)
from app.models.appointment import Appointment
from app.models.enums import AppointmentStatus, AuditAction, UserRole
from app.models.user import User
from app.repositories.appointment_repository import AppointmentRepository
from app.repositories.patient_repository import PatientRepository
from app.repositories.user_repository import UserRepository
from app.schemas.appointment import AppointmentCreate
from app.services.audit_service import AuditService
from app.services.encounter_reference import require_patient_encounter

_ALLOWED_TRANSITIONS: dict[AppointmentStatus, set[AppointmentStatus]] = {
    AppointmentStatus.SCHEDULED: {AppointmentStatus.COMPLETED, AppointmentStatus.CANCELLED},
    AppointmentStatus.COMPLETED: set(),
    AppointmentStatus.CANCELLED: set(),
}


class AppointmentService:
    """Use cases for creating, retrieving, and cancelling appointments.

    NOTE ON TRANSACTION BOUNDARIES: mutating methods do NOT call
    ``session.commit()`` themselves. An overlap lost to the exclusion
    constraint rolls back only the appointment INSERT (a savepoint), so a
    caller can still record its own outcome in the same transaction. See
    ``PatientService`` for why services do not commit (Phase 2 spec
    Sections 15 and 18).
    """

    def __init__(self, session: Session) -> None:
        self._session = session
        self._appointments = AppointmentRepository(session)
        self._patients = PatientRepository(session)
        self._users = UserRepository(session)
        self._audit = AuditService(session)

    def create_appointment(
        self,
        payload: AppointmentCreate,
        *,
        current_user: User,
        correlation_id: str | None = None,
    ) -> Appointment:
        try:
            return self._create_appointment(
                payload, current_user=current_user, correlation_id=correlation_id
            )
        except DBAPIError as exc:
            if not is_retryable_transaction_error(exc):
                raise
            self._session.rollback()
            raise TransactionRetryableError() from exc

    def _create_appointment(
        self,
        payload: AppointmentCreate,
        *,
        current_user: User,
        correlation_id: str | None = None,
    ) -> Appointment:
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

        require_patient_encounter(self._session, payload.encounter_id, patient_id=patient.id)

        conflict = self._appointments.find_overlapping(
            doctor_id=payload.doctor_id,
            scheduled_start=payload.scheduled_start,
            scheduled_end=payload.scheduled_end,
        )
        if conflict is not None:
            raise AppointmentOverlapError()

        try:
            # Savepoint: an exclusion violation rolls back only this INSERT.
            # A deadlock aborts the whole transaction and is handled by
            # ``create_appointment``, which rolls the session back.
            with self._session.begin_nested():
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
            if is_appointment_overlap_violation(exc):
                raise AppointmentOverlapError() from exc
            raise DatabaseConstraintError() from exc

        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.APPOINTMENT_CREATED.value,
            correlation_id=correlation_id,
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
        self.get_appointment(appointment_id, current_user=current_user)
        # Authorized above; now decide on the locked, current row (BE-16).
        appointment = self._appointments.lock_for_update(appointment_id)
        if appointment is None:
            raise AppointmentNotFoundError()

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


_OVERLAP_CONSTRAINT = "ex_appointments_doctor_time_overlap"
_EXCLUSION_SQLSTATE = "23P01"
# deadlock_detected, serialization_failure, in_failed_sql_transaction.
_RETRYABLE_SQLSTATES = frozenset({"40P01", "40001", "25P02"})


def _sqlstate(exc: BaseException) -> str | None:
    orig = getattr(exc, "orig", None)
    state = getattr(orig, "sqlstate", None)
    return state if isinstance(state, str) else None


def _constraint_name(exc: BaseException) -> str | None:
    orig = getattr(exc, "orig", None)
    diag = getattr(orig, "diag", None)
    name = getattr(diag, "constraint_name", None)
    return name if isinstance(name, str) else None


def is_appointment_overlap_violation(exc: IntegrityError) -> bool:
    """True only for this table's doctor-time exclusion constraint."""

    return _sqlstate(exc) == _EXCLUSION_SQLSTATE and _constraint_name(exc) == _OVERLAP_CONSTRAINT


def is_retryable_transaction_error(exc: DBAPIError) -> bool:
    """True for deadlock, serialization failure, or an aborted transaction.

    Classification uses the PostgreSQL SQLSTATE on the driver exception.
    Message text is ignored.
    """

    return _sqlstate(exc) in _RETRYABLE_SQLSTATES
