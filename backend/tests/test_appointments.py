"""Appointment tests: scheduling validation, double-booking prevention,
authorization, and lifecycle."""

from __future__ import annotations

import threading
import uuid
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.models.enums import UserRole
from app.models.user import User
from app.services.appointment_service import AppointmentService
from tests.conftest import auth_header
from tests.helpers import create_appointment, create_patient
from tests.raw_factories import make_patient, make_user

# --- create / validation -----------------------------------------------------


def test_admin_can_create_appointment(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))

    body = create_appointment(
        client, auth_header(admin_user), patient_id=patient["id"], doctor_id=str(doctor_user.id)
    )

    assert body["status"] == "scheduled"
    assert body["patient_id"] == patient["id"]


def test_doctor_cannot_create_appointment(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))

    response = client.post(
        "/api/v1/appointments",
        json={
            "patient_id": patient["id"],
            "doctor_id": str(doctor_user.id),
            "scheduled_start": datetime.now(UTC).isoformat(),
            "scheduled_end": (datetime.now(UTC) + timedelta(minutes=30)).isoformat(),
            "reason": "Checkup",
        },
        headers=auth_header(doctor_user),
    )

    assert response.status_code == 403


def test_appointment_end_before_start_is_rejected(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))
    start = datetime.now(UTC) + timedelta(days=1)

    response = client.post(
        "/api/v1/appointments",
        json={
            "patient_id": patient["id"],
            "doctor_id": str(doctor_user.id),
            "scheduled_start": start.isoformat(),
            "scheduled_end": (start - timedelta(minutes=30)).isoformat(),
            "reason": "Checkup",
        },
        headers=auth_header(admin_user),
    )

    assert response.status_code == 400
    assert response.json()["error_code"] == "invalid_scheduling_data"


def test_appointment_zero_duration_is_rejected(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))
    start = datetime.now(UTC) + timedelta(days=1)

    response = client.post(
        "/api/v1/appointments",
        json={
            "patient_id": patient["id"],
            "doctor_id": str(doctor_user.id),
            "scheduled_start": start.isoformat(),
            "scheduled_end": start.isoformat(),
            "reason": "Checkup",
        },
        headers=auth_header(admin_user),
    )

    assert response.status_code == 400
    assert response.json()["error_code"] == "invalid_scheduling_data"


def test_appointment_with_nonexistent_patient_returns_404(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    start = datetime.now(UTC) + timedelta(days=1)

    response = client.post(
        "/api/v1/appointments",
        json={
            "patient_id": str(uuid.uuid4()),
            "doctor_id": str(doctor_user.id),
            "scheduled_start": start.isoformat(),
            "scheduled_end": (start + timedelta(minutes=30)).isoformat(),
            "reason": "Checkup",
        },
        headers=auth_header(admin_user),
    )

    assert response.status_code == 404
    assert response.json()["error_code"] == "patient_not_found"


def test_appointment_with_non_doctor_reference_returns_400(
    client: TestClient, admin_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))
    start = datetime.now(UTC) + timedelta(days=1)

    response = client.post(
        "/api/v1/appointments",
        json={
            "patient_id": patient["id"],
            "doctor_id": str(admin_user.id),
            "scheduled_start": start.isoformat(),
            "scheduled_end": (start + timedelta(minutes=30)).isoformat(),
            "reason": "Checkup",
        },
        headers=auth_header(admin_user),
    )

    assert response.status_code == 400
    assert response.json()["error_code"] == "invalid_encounter_reference"


# --- overlap / double-booking -------------------------------------------------


def test_overlapping_appointment_for_same_doctor_is_rejected(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    patient_a = create_patient(client, auth_header(admin_user))
    patient_b = create_patient(client, auth_header(admin_user))
    start = datetime.now(UTC) + timedelta(days=2)
    end = start + timedelta(minutes=30)

    first = create_appointment(
        client,
        auth_header(admin_user),
        patient_id=patient_a["id"],
        doctor_id=str(doctor_user.id),
        scheduled_start=start.isoformat(),
        scheduled_end=end.isoformat(),
    )
    assert first["status"] == "scheduled"

    # Overlapping by 15 minutes with the same doctor.
    overlap_start = start + timedelta(minutes=15)
    overlap_end = overlap_start + timedelta(minutes=30)
    response = client.post(
        "/api/v1/appointments",
        json={
            "patient_id": patient_b["id"],
            "doctor_id": str(doctor_user.id),
            "scheduled_start": overlap_start.isoformat(),
            "scheduled_end": overlap_end.isoformat(),
            "reason": "Checkup",
        },
        headers=auth_header(admin_user),
    )

    assert response.status_code == 409
    assert response.json()["error_code"] == "appointment_overlap"


def test_back_to_back_non_overlapping_appointments_are_allowed(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    patient_a = create_patient(client, auth_header(admin_user))
    patient_b = create_patient(client, auth_header(admin_user))
    start = datetime.now(UTC) + timedelta(days=3)
    end = start + timedelta(minutes=30)

    create_appointment(
        client,
        auth_header(admin_user),
        patient_id=patient_a["id"],
        doctor_id=str(doctor_user.id),
        scheduled_start=start.isoformat(),
        scheduled_end=end.isoformat(),
    )

    second = create_appointment(
        client,
        auth_header(admin_user),
        patient_id=patient_b["id"],
        doctor_id=str(doctor_user.id),
        scheduled_start=end.isoformat(),
        scheduled_end=(end + timedelta(minutes=30)).isoformat(),
    )

    assert second["status"] == "scheduled"


def test_concurrent_overlapping_appointment_requests_only_one_succeeds(
    raw_session_factory,
) -> None:
    """The DB-level ``EXCLUDE USING gist`` constraint (Section 13) is the
    real race-safe guarantee, not just the application-level pre-check.
    Two genuinely concurrent transactions both attempt to book the same
    doctor for overlapping windows; only one must succeed."""

    setup_session = raw_session_factory()
    admin = make_user(setup_session, role=UserRole.ADMIN)
    doctor = make_user(setup_session, role=UserRole.DOCTOR)
    patient_a = make_patient(setup_session, created_by_id=admin.id)
    patient_b = make_patient(setup_session, created_by_id=admin.id)
    setup_session.close()

    start = datetime.now(UTC) + timedelta(days=10)
    end = start + timedelta(minutes=30)

    barrier = threading.Barrier(2)
    results: dict[str, object] = {}

    def _attempt(name: str, patient_id: uuid.UUID) -> None:
        session = raw_session_factory()
        try:
            service = AppointmentService(session)
            local_admin = session.get(type(admin), admin.id)
            from app.schemas.appointment import AppointmentCreate

            payload = AppointmentCreate(
                patient_id=patient_id,
                doctor_id=doctor.id,
                encounter_id=None,
                scheduled_start=start,
                scheduled_end=end,
                reason="Concurrent booking attempt",
            )
            barrier.wait()
            try:
                service.create_appointment(payload, current_user=local_admin)
                session.commit()
                results[name] = "success"
            except Exception as exc:  # noqa: BLE001
                session.rollback()
                results[name] = exc
        finally:
            session.close()

    thread_a = threading.Thread(target=_attempt, args=("a", patient_a.id))
    thread_b = threading.Thread(target=_attempt, args=("b", patient_b.id))
    thread_a.start()
    thread_b.start()
    thread_a.join(timeout=10)
    thread_b.join(timeout=10)

    outcomes = list(results.values())
    successes = [outcome for outcome in outcomes if outcome == "success"]
    failures = [outcome for outcome in outcomes if not isinstance(outcome, str)]

    assert len(successes) == 1, f"expected exactly one winner, got: {results}"
    assert len(failures) == 1, f"expected exactly one loser, got: {results}"
    assert type(failures[0]).__name__ == "AppointmentOverlapError"

    verify_session = raw_session_factory()
    from sqlalchemy import select

    from app.models.appointment import Appointment

    booked = (
        verify_session.execute(
            select(Appointment).where(
                Appointment.doctor_id == doctor.id,
                Appointment.scheduled_start == start,
            )
        )
        .scalars()
        .all()
    )
    assert len(booked) == 1


# --- authorization / scoping ---------------------------------------------------


def test_doctor_can_only_see_own_appointments(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))
    create_appointment(
        client, auth_header(admin_user), patient_id=patient["id"], doctor_id=str(doctor_user.id)
    )

    response = client.get("/api/v1/appointments", headers=auth_header(doctor_user))

    assert response.status_code == 200
    body = response.json()
    assert all(item["doctor_id"] == str(doctor_user.id) for item in body["items"])


def test_doctor_cannot_retrieve_another_doctors_appointment_idor(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))
    appointment = create_appointment(
        client, auth_header(admin_user), patient_id=patient["id"], doctor_id=str(doctor_user.id)
    )

    register_response = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"doctor.b.{uuid.uuid4().hex[:8]}@mediflow.example.com",
            "password": "AnotherStrongPass1",
            "full_name": "Dr. B",
            "role": "doctor",
        },
    )
    login_response = client.post(
        "/api/v1/auth/login",
        data={"username": register_response.json()["email"], "password": "AnotherStrongPass1"},
    )
    other_doctor_headers = {"Authorization": f"Bearer {login_response.json()['access_token']}"}

    response = client.get(f"/api/v1/appointments/{appointment['id']}", headers=other_doctor_headers)

    assert response.status_code == 404
    assert response.json()["error_code"] == "appointment_not_found"


# --- lifecycle -----------------------------------------------------------------


def test_admin_can_cancel_appointment(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))
    appointment = create_appointment(
        client, auth_header(admin_user), patient_id=patient["id"], doctor_id=str(doctor_user.id)
    )

    response = client.patch(
        f"/api/v1/appointments/{appointment['id']}/status",
        json={"status": "cancelled"},
        headers=auth_header(admin_user),
    )

    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"


def test_cancelled_appointment_cannot_transition_further(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))
    appointment = create_appointment(
        client, auth_header(admin_user), patient_id=patient["id"], doctor_id=str(doctor_user.id)
    )
    client.patch(
        f"/api/v1/appointments/{appointment['id']}/status",
        json={"status": "cancelled"},
        headers=auth_header(admin_user),
    )

    response = client.patch(
        f"/api/v1/appointments/{appointment['id']}/status",
        json={"status": "completed"},
        headers=auth_header(admin_user),
    )

    assert response.status_code == 409
    assert response.json()["error_code"] == "invalid_state_transition"


def test_cancelling_an_appointment_frees_the_slot(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    """A cancelled appointment's time slot must become bookable again —
    the overlap exclusion is scoped to ``status = 'scheduled'``."""

    patient_a = create_patient(client, auth_header(admin_user))
    patient_b = create_patient(client, auth_header(admin_user))
    start = datetime.now(UTC) + timedelta(days=20)
    end = start + timedelta(minutes=30)

    first = create_appointment(
        client,
        auth_header(admin_user),
        patient_id=patient_a["id"],
        doctor_id=str(doctor_user.id),
        scheduled_start=start.isoformat(),
        scheduled_end=end.isoformat(),
    )
    client.patch(
        f"/api/v1/appointments/{first['id']}/status",
        json={"status": "cancelled"},
        headers=auth_header(admin_user),
    )

    second = create_appointment(
        client,
        auth_header(admin_user),
        patient_id=patient_b["id"],
        doctor_id=str(doctor_user.id),
        scheduled_start=start.isoformat(),
        scheduled_end=end.isoformat(),
    )

    assert second["status"] == "scheduled"
