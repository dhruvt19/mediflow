"""Appointment database errors stay distinct from appointment overlap."""

from __future__ import annotations

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError, OperationalError

from app.core.exceptions import (
    AppointmentOverlapError,
    DatabaseConstraintError,
    TransactionRetryableError,
)
from app.models.appointment import Appointment
from app.models.audit_event import AuditEvent
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.appointment import AppointmentCreate
from app.services.appointment_service import AppointmentService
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
    assert caught.value.status_code == 409
    cause = caught.value.__cause__
    assert getattr(cause.orig, "sqlstate", None) == "23P01"
    assert cause.orig.diag.constraint_name == "ex_appointments_doctor_time_overlap"
    assert session.is_active  # The exclusion INSERT's savepoint was rolled back.
    assert (
        session.scalar(
            select(func.count()).select_from(Appointment).where(Appointment.doctor_id == doctor.id)
        )
        == 1
    )
    session.rollback()
    assert not session.in_transaction()
    assert (
        session.scalar(
            select(func.count()).select_from(Appointment).where(Appointment.doctor_id == doctor.id)
        )
        == 0
    )
    session.close()


def test_a_missing_encounter_is_rejected_before_the_database(raw_session_factory) -> None:
    """AUD-013: a missing visit is a 400 now, not a foreign-key 500."""

    from app.core.exceptions import InvalidEncounterReferenceError

    session = raw_session_factory()
    doctor = make_user(session, role=UserRole.DOCTOR)
    patient = make_patient(session, created_by_id=doctor.id)
    start, end = _slot()
    with pytest.raises(InvalidEncounterReferenceError):
        AppointmentService(session).create_appointment(
            _payload(
                patient_id=patient.id,
                doctor_id=doctor.id,
                start=start,
                end=end,
                encounter_id=uuid.uuid4(),
            ),
            current_user=doctor,
        )
    session.rollback()
    session.close()


def test_unrelated_integrity_error_is_not_appointment_overlap(
    raw_session_factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The AUD-013 pre-check now rejects a missing visit first. The database-level
    # classification still matters (e.g. a visit deleted between check and insert),
    # so this exercises the foreign-key path with the pre-check bypassed.
    from app.services import appointment_service

    monkeypatch.setattr(appointment_service, "require_patient_encounter", lambda *a, **k: None)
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
    start, end = _slot()
    # An earlier uncommitted mutation and its audit must also be rolled back.
    AppointmentService(session).create_appointment(
        _payload(patient_id=patient_id, doctor_id=doctor_id, start=start, end=end),
        current_user=actor,
    )
    with pytest.raises(DBAPIError):
        session.execute(text("SELECT 1/0"))
    with pytest.raises(TransactionRetryableError) as caught:
        AppointmentService(session).create_appointment(
            _payload(patient_id=patient_id, doctor_id=doctor_id, start=start, end=end),
            current_user=actor,
        )
    assert caught.value.error_code == "transaction_retryable"
    assert caught.value.status_code == 503
    assert getattr(caught.value.__cause__.orig, "sqlstate", None) == "25P02"
    assert not session.in_transaction()
    assert session.execute(text("SELECT 1")).scalar_one() == 1
    session.close()

    verify = raw_session_factory()
    try:
        booked = verify.execute(
            select(func.count()).select_from(Appointment).where(Appointment.doctor_id == doctor_id)
        ).scalar_one()
        assert booked == 0
        assert (
            verify.scalar(
                select(func.count()).select_from(AuditEvent).where(AuditEvent.actor_id == doctor_id)
            )
            == 0
        )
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

    barrier = threading.Barrier(2)
    start, end = _slot()

    def _attempt(held: int, wanted: int, offset: int) -> uuid.UUID | TransactionRetryableError:
        session = raw_session_factory()
        try:
            session.execute(text("SET LOCAL lock_timeout = '5s'"))
            service = AppointmentService(session)
            original_create = service._appointments.create

            def _create_then_deadlock(**kwargs):
                appointment = original_create(**kwargs)
                # Transaction locks release on rollback, so the survivor does
                # not depend on a session lock timeout to finish.
                session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": held})
                barrier.wait(timeout=10)
                session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": wanted})
                return appointment

            service._appointments.create = _create_then_deadlock
            try:
                appointment = service.create_appointment(
                    _payload(
                        patient_id=patient_id,
                        doctor_id=doctor_id,
                        start=start + timedelta(hours=offset),
                        end=end + timedelta(hours=offset),
                    ),
                    current_user=actor,
                )
                session.commit()
                return appointment.id
            except TransactionRetryableError as exc:
                assert isinstance(exc.__cause__, OperationalError)
                assert getattr(exc.__cause__.orig, "sqlstate", None) == "40P01"
                assert (exc.status_code, exc.error_code) == (503, "transaction_retryable")
                assert not session.in_transaction()
                assert session.execute(text("SELECT 1")).scalar_one() == 1
                return exc
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(_attempt, 41, 42, 0),
            executor.submit(_attempt, 42, 41, 1),
        ]
        outcomes = [future.result(timeout=20) for future in futures]
    winners = [outcome for outcome in outcomes if isinstance(outcome, uuid.UUID)]
    assert len(winners) == 1
    assert sum(isinstance(outcome, TransactionRetryableError) for outcome in outcomes) == 1
    with raw_session_factory() as verify:
        assert (
            verify.scalars(select(Appointment.id).where(Appointment.doctor_id == doctor_id)).all()
            == winners
        )
        assert (
            verify.scalars(
                select(AuditEvent.entity_id).where(AuditEvent.actor_id == doctor_id)
            ).all()
            == winners
        )


def test_real_serialization_failure_is_retryable(raw_session_factory) -> None:
    setup = raw_session_factory()
    doctor = make_user(setup, role=UserRole.DOCTOR, full_name="Serializable Doctor")
    patient = make_patient(setup, created_by_id=doctor.id)
    doctor_id = doctor.id
    patient_id = patient.id
    setup.expunge(doctor)
    setup.close()

    first = raw_session_factory()
    second = raw_session_factory()
    try:
        first.connection(execution_options={"isolation_level": "SERIALIZABLE"})
        first.execute(text("SET LOCAL lock_timeout = '5s'"))
        service = AppointmentService(first)
        original_create = service._appointments.create

        def _create_then_serialize(**kwargs):
            original_create(**kwargs)
            # The service has read the doctor in the SERIALIZABLE snapshot.
            # A peer commit makes this update fail with actual SQLSTATE 40001.
            second.execute(
                text("UPDATE users SET full_name = :name WHERE id = :id"),
                {"id": doctor_id, "name": "Updated by peer"},
            )
            second.commit()
            first.execute(
                text("UPDATE users SET full_name = :name WHERE id = :id"),
                {"id": doctor_id, "name": "Updated by first"},
            )

        service._appointments.create = _create_then_serialize
        start, end = _slot()
        with pytest.raises(TransactionRetryableError) as caught:
            service.create_appointment(
                _payload(patient_id=patient_id, doctor_id=doctor_id, start=start, end=end),
                current_user=doctor,
            )
        assert isinstance(caught.value.__cause__, OperationalError)
        assert getattr(caught.value.__cause__.orig, "sqlstate", None) == "40001"
        assert (caught.value.status_code, caught.value.error_code) == (503, "transaction_retryable")
        assert not first.in_transaction()
        assert first.execute(text("SELECT 1")).scalar_one() == 1
        assert (
            first.scalar(
                select(func.count())
                .select_from(Appointment)
                .where(Appointment.doctor_id == doctor_id)
            )
            == 0
        )
        assert (
            first.scalar(
                select(func.count()).select_from(AuditEvent).where(AuditEvent.actor_id == doctor_id)
            )
            == 0
        )
    finally:
        first.rollback()
        first.close()
        second.close()
