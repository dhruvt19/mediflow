"""Appointment database errors stay distinct from appointment overlap."""

from __future__ import annotations

import threading
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.orm import Session

from app.core.exceptions import (
    AppointmentOverlapError,
    DatabaseConstraintError,
    TransactionRetryableError,
)
from app.models.appointment import Appointment
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.appointment import AppointmentCreate
from app.services.appointment_service import (
    AppointmentService,
    is_retryable_transaction_error,
)
from tests.raw_factories import make_patient, make_user


def _slot() -> tuple[datetime, datetime]:
    start = datetime.now(UTC) + timedelta(days=20)
    return start, start + timedelta(minutes=20)


def _payload(
    *,
    patient_id: uuid.UUID,
    doctor_id: uuid.UUID,
    start: datetime,
    end: datetime,
    encounter_id: uuid.UUID | None = None,
) -> AppointmentCreate:
    return AppointmentCreate(
        patient_id=patient_id,
        doctor_id=doctor_id,
        encounter_id=encounter_id,
        scheduled_start=start,
        scheduled_end=end,
        reason="Classification check",
    )


def test_exclusion_constraint_is_appointment_overlap(
    raw_session_factory,
) -> None:
    session = raw_session_factory()
    doctor = make_user(session, role=UserRole.DOCTOR)
    patient = make_patient(session, created_by_id=doctor.id)
    start, end = _slot()
    service = AppointmentService(session)
    service.create_appointment(
        _payload(patient_id=patient.id, doctor_id=doctor.id, start=start, end=end),
        current_user=doctor,
    )
    service._appointments.find_overlapping = lambda **_kwargs: None  # type: ignore[method-assign]
    with pytest.raises(AppointmentOverlapError) as caught:
        service.create_appointment(
            _payload(patient_id=patient.id, doctor_id=doctor.id, start=start, end=end),
            current_user=doctor,
        )
    assert caught.value.error_code == "appointment_overlap"
    session.rollback()
    session.close()


def test_unrelated_integrity_error_is_not_appointment_overlap(raw_session_factory) -> None:
    session = raw_session_factory()
    doctor = make_user(session, role=UserRole.DOCTOR)
    patient = make_patient(session, created_by_id=doctor.id)
    start, end = _slot()
    missing_encounter = uuid.uuid4()
    service = AppointmentService(session)
    with pytest.raises(DatabaseConstraintError) as caught:
        service.create_appointment(
            _payload(
                patient_id=patient.id,
                doctor_id=doctor.id,
                start=start,
                end=end,
                encounter_id=missing_encounter,
            ),
            current_user=doctor,
        )
    assert caught.value.error_code == "database_constraint_violation"
    assert caught.value.error_code != "appointment_overlap"
    remaining = session.execute(
        select(func.count())
        .select_from(Appointment)
        .where(Appointment.encounter_id == missing_encounter)
    ).scalar_one()
    assert remaining == 0
    session.rollback()
    session.close()


def test_aborted_transaction_is_retryable_and_not_overlap(raw_session_factory) -> None:
    setup = raw_session_factory()
    doctor = make_user(setup, role=UserRole.DOCTOR)
    patient = make_patient(setup, created_by_id=doctor.id)
    doctor_id = doctor.id
    patient_id = patient.id
    setup.close()

    session = raw_session_factory()
    actor = session.get(User, doctor_id)
    assert actor is not None
    with pytest.raises(DBAPIError):
        session.execute(text("SELECT 1/0"))
    start, end = _slot()
    with pytest.raises(TransactionRetryableError) as caught:
        AppointmentService(session).create_appointment(
            _payload(patient_id=patient_id, doctor_id=doctor_id, start=start, end=end),
            current_user=actor,
        )
    assert caught.value.error_code == "transaction_retryable"
    session.close()

    verify = raw_session_factory()
    try:
        booked = verify.execute(
            select(func.count()).select_from(Appointment).where(Appointment.doctor_id == doctor_id)
        ).scalar_one()
        assert booked == 0
    finally:
        verify.close()


def test_real_deadlock_is_retryable_and_not_overlap(raw_session_factory) -> None:
    setup = raw_session_factory()
    doctor = make_user(setup, role=UserRole.DOCTOR)
    patient = make_patient(setup, created_by_id=doctor.id)
    doctor_id = doctor.id
    patient_id = patient.id
    setup.close()
    actor_session = raw_session_factory()
    actor = actor_session.get(User, doctor_id)
    assert actor is not None
    actor_session.expunge(actor)
    actor_session.close()

    first = raw_session_factory()
    second = raw_session_factory()
    errors: dict[str, BaseException] = {}
    barrier = threading.Barrier(2)

    def _lock(name: str, session: Session, held: int, wanted: int) -> None:
        try:
            session.execute(text("SET LOCAL lock_timeout = '5s'"))
            session.execute(text("SELECT pg_advisory_lock(:key)"), {"key": held})
            barrier.wait(timeout=10)
            session.execute(text("SELECT pg_advisory_lock(:key)"), {"key": wanted})
        except Exception as exc:  # noqa: BLE001 - the deadlock is the subject
            errors[name] = exc

    threads = [
        threading.Thread(target=_lock, args=("a", first, 41, 42)),
        threading.Thread(target=_lock, args=("b", second, 42, 41)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)

    try:
        assert any(isinstance(exc, OperationalError) for exc in errors.values()), errors
        deadlock = next(exc for exc in errors.values() if isinstance(exc, OperationalError))
        assert is_retryable_transaction_error(deadlock) is True
        victim = first if errors.get("a") is deadlock else second
        start, end = _slot()
        with pytest.raises(TransactionRetryableError) as caught:
            AppointmentService(victim).create_appointment(
                _payload(patient_id=patient_id, doctor_id=doctor_id, start=start, end=end),
                current_user=actor,
            )
        assert caught.value.error_code == "transaction_retryable"
    finally:
        for session in (first, second):
            session.rollback()
            session.execute(text("SELECT pg_advisory_unlock_all()"))
            session.commit()
            session.close()


def test_real_serialization_failure_is_retryable(raw_session_factory) -> None:
    setup = raw_session_factory()
    doctor = make_user(setup, role=UserRole.DOCTOR, full_name="Serializable Doctor")
    doctor_id = doctor.id
    setup.close()

    first = raw_session_factory()
    second = raw_session_factory()
    try:
        first.connection(execution_options={"isolation_level": "SERIALIZABLE"})
        second.connection(execution_options={"isolation_level": "SERIALIZABLE"})
        first.execute(text("SET LOCAL lock_timeout = '5s'"))
        second.execute(text("SET LOCAL lock_timeout = '5s'"))
        first.execute(text("SELECT full_name FROM users WHERE id = :id"), {"id": doctor_id})
        second.execute(
            text("UPDATE users SET full_name = :name WHERE id = :id"),
            {"id": doctor_id, "name": "Updated by peer"},
        )
        second.commit()
        with pytest.raises(OperationalError) as caught:
            first.execute(
                text("UPDATE users SET full_name = :name WHERE id = :id"),
                {"id": doctor_id, "name": "Updated by first"},
            )
        assert is_retryable_transaction_error(caught.value) is True
        assert caught.value.orig is not None
        assert getattr(caught.value.orig, "sqlstate", None) == "40001"
    finally:
        first.rollback()
        first.close()
        second.close()
