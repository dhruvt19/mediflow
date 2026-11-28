"""AUD-044: page reads cost a constant number of queries, whatever the page size."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import event, func, select
from sqlalchemy.orm import Session

from app.models.audit_event import AuditEvent
from app.models.enums import AppointmentStatus, AuditAction, ClinicalDocumentStatus, UserRole
from app.models.user import User
from app.services.patient_access import PatientAccessService
from app.services.patient_history_service import PatientHistoryService
from tests.conftest import auth_header
from tests.raw_factories import (
    make_appointment,
    make_clinical_document,
    make_encounter,
    make_intake_record,
    make_patient,
    make_user,
)


@contextmanager
def _count_queries(session: Session) -> Iterator[list[str]]:
    statements: list[str] = []
    connection = session.connection()

    def record(_conn, _cursor, statement, *_args) -> None:
        statements.append(statement)

    event.listen(connection, "before_cursor_execute", record)
    try:
        yield statements
    finally:
        event.remove(connection, "before_cursor_execute", record)


def _patient_with_history(db_session: Session, admin: User, doctor: User, *, visits: int):
    patient = make_patient(db_session, created_by_id=admin.id)
    for _ in range(visits):
        encounter = make_encounter(
            db_session, patient_id=patient.id, assigned_doctor_id=doctor.id, created_by_id=admin.id
        )
        make_intake_record(db_session, encounter_id=encounter.id, recorded_by_id=doctor.id)
        make_intake_record(db_session, encounter_id=encounter.id, recorded_by_id=doctor.id)
        for _ in range(2):
            make_clinical_document(
                db_session,
                encounter_id=encounter.id,
                authored_by_id=doctor.id,
                status=ClinicalDocumentStatus.FINALIZED,
            )
    return patient


def test_history_costs_the_same_queries_for_two_or_ten_visits(
    db_session: Session, admin_user: User, doctor_user: User
) -> None:
    small = _patient_with_history(db_session, admin_user, doctor_user, visits=2)
    large = _patient_with_history(db_session, admin_user, doctor_user, visits=10)
    service = PatientHistoryService(db_session)

    with _count_queries(db_session) as for_small:
        small_history = service.get_history(small.id, current_user=admin_user)
    with _count_queries(db_session) as for_large:
        large_history = service.get_history(large.id, current_user=admin_user)

    assert len(small_history.prior_encounters) == 2
    assert len(large_history.prior_encounters) == 10
    assert all(len(item.documents) == 2 for item in large_history.prior_encounters)
    assert all(item.intake_id is not None for item in large_history.prior_encounters)
    assert len(for_large) == len(for_small), (len(for_small), len(for_large))


def test_readable_patients_agrees_with_the_single_patient_rule(
    db_session: Session, admin_user: User
) -> None:
    doctor = make_user(db_session, role=UserRole.DOCTOR)
    start = datetime.now(UTC) + timedelta(days=40)
    via_encounter = make_patient(db_session, created_by_id=admin_user.id)
    make_encounter(
        db_session,
        patient_id=via_encounter.id,
        assigned_doctor_id=doctor.id,
        created_by_id=admin_user.id,
    )
    via_appointment = make_patient(db_session, created_by_id=admin_user.id)
    make_appointment(
        db_session,
        patient_id=via_appointment.id,
        doctor_id=doctor.id,
        created_by_id=admin_user.id,
        scheduled_start=start,
        scheduled_end=start + timedelta(minutes=20),
    )
    cancelled_only = make_patient(db_session, created_by_id=admin_user.id)
    make_appointment(
        db_session,
        patient_id=cancelled_only.id,
        doctor_id=doctor.id,
        created_by_id=admin_user.id,
        scheduled_start=start + timedelta(hours=2),
        scheduled_end=start + timedelta(hours=2, minutes=20),
        status=AppointmentStatus.CANCELLED,
    )
    unrelated = make_patient(db_session, created_by_id=admin_user.id)
    ids = [via_encounter.id, via_appointment.id, cancelled_only.id, unrelated.id, uuid.uuid4()]
    access = PatientAccessService(db_session)

    for user in (doctor, admin_user):
        batch = {patient.id for patient in access.readable_patients(ids, current_user=user)}
        single = {pid for pid in ids[:4] if access.may_read(pid, current_user=user)}
        assert batch == single, user.role


def test_names_endpoint_returns_readable_names_and_audits_each_once(
    client: TestClient, db_session: Session, admin_user: User, doctor_user: User
) -> None:
    mine = make_patient(db_session, created_by_id=admin_user.id)
    make_encounter(
        db_session,
        patient_id=mine.id,
        assigned_doctor_id=doctor_user.id,
        created_by_id=admin_user.id,
    )
    theirs = make_patient(db_session, created_by_id=admin_user.id)

    response = client.get(
        "/api/v1/patients/names",
        params=[("ids", str(mine.id)), ("ids", str(theirs.id)), ("ids", str(uuid.uuid4()))],
        headers=auth_header(doctor_user),
    )

    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert [item["id"] for item in items] == [str(mine.id)]
    assert set(items[0]) == {"id", "first_name", "last_name"}  # no contact details
    viewed = db_session.scalar(
        select(func.count())
        .select_from(AuditEvent)
        .where(
            AuditEvent.actor_id == doctor_user.id,
            AuditEvent.action == AuditAction.PATIENT_VIEWED.value,
            AuditEvent.entity_id == mine.id,
        )
    )
    assert viewed == 1


def test_names_lookup_costs_the_same_queries_for_three_or_thirty_patients(
    client: TestClient, db_session: Session, admin_user: User
) -> None:
    few = [make_patient(db_session, created_by_id=admin_user.id).id for _ in range(3)]
    many = [make_patient(db_session, created_by_id=admin_user.id).id for _ in range(30)]

    def lookup(ids: list[uuid.UUID]) -> int:
        with _count_queries(db_session) as statements:
            response = client.get(
                "/api/v1/patients/names",
                params=[("ids", str(pid)) for pid in ids],
                headers=auth_header(admin_user),
            )
        assert response.status_code == 200
        assert len(response.json()["items"]) == len(ids)
        return len(statements)

    assert lookup(many) == lookup(few)


def test_names_lookup_is_bounded(client: TestClient, admin_user: User) -> None:
    too_many = [("ids", str(uuid.uuid4())) for _ in range(101)]
    response = client.get(
        "/api/v1/patients/names", params=too_many, headers=auth_header(admin_user)
    )
    assert response.status_code == 422
