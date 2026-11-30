"""Appointment tests: scheduling validation, double-booking prevention,
authorization, and lifecycle."""

from __future__ import annotations

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.exceptions import AppointmentOverlapError, TransactionRetryableError
from app.models.appointment import Appointment
from app.models.audit_event import AuditEvent
from app.models.enums import AppointmentStatus, AuditAction, UserRole
from app.models.idempotency_key import IdempotencyKey
from app.models.user import User
from app.schemas.appointment import AppointmentCreate, AppointmentPublic
from app.services.appointment_service import AppointmentService
from app.services.idempotency_service import IdempotencyService, compute_request_fingerprint
from tests.conftest import auth_header
from tests.helpers import create_appointment, create_encounter, create_patient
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


def test_appointment_visit_must_belong_to_the_same_patient(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    """AUD-013: a foreign visit was accepted (201) and a missing one was a 500."""

    headers = auth_header(admin_user)
    patient = create_patient(client, headers)
    other = create_patient(client, headers)
    own_visit = create_encounter(
        client, headers, patient_id=patient["id"], assigned_doctor_id=str(doctor_user.id)
    )
    foreign_visit = create_encounter(
        client, headers, patient_id=other["id"], assigned_doctor_id=str(doctor_user.id)
    )
    start = datetime.now(UTC) + timedelta(days=3)

    def _post(encounter_id: str, offset_hours: int) -> object:
        slot = start + timedelta(hours=offset_hours)
        return client.post(
            "/api/v1/appointments",
            json={
                "patient_id": patient["id"],
                "doctor_id": str(doctor_user.id),
                "encounter_id": encounter_id,
                "scheduled_start": slot.isoformat(),
                "scheduled_end": (slot + timedelta(minutes=30)).isoformat(),
                "reason": "Follow-up",
            },
            headers=headers,
        )

    for bad in (foreign_visit["id"], str(uuid.uuid4())):
        response = _post(bad, 0)
        assert response.status_code == 400, response.text
        assert response.json()["error_code"] == "invalid_encounter_reference"
    created = _post(own_visit["id"], 1)
    assert created.status_code == 201, created.text
    assert created.json()["encounter_id"] == own_visit["id"]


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
    """One committed winner; explicit same-key recovery after a retryable loser."""

    setup_session = raw_session_factory()
    admin = make_user(setup_session, role=UserRole.ADMIN)
    doctor = make_user(setup_session, role=UserRole.DOCTOR)
    patient_a = make_patient(setup_session, created_by_id=admin.id)
    patient_b = make_patient(setup_session, created_by_id=admin.id)
    setup_session.close()

    start = datetime.now(UTC) + timedelta(days=10)
    end = start + timedelta(minutes=30)

    barrier = threading.Barrier(2)
    endpoint = "POST /api/v1/appointments"
    payloads = {
        name: AppointmentCreate(
            patient_id=patient_id,
            doctor_id=doctor.id,
            encounter_id=None,
            scheduled_start=start,
            scheduled_end=end,
            reason="Concurrent booking attempt",
        )
        for name, patient_id in (("a", patient_a.id), ("b", patient_b.id))
    }
    keys = {name: str(uuid.uuid4()) for name in payloads}

    def _attempt(name: str, *, synchronize: bool) -> dict | Exception:
        session = raw_session_factory()
        try:
            service = AppointmentService(session)
            local_admin = session.get(User, admin.id)
            assert local_admin is not None
            payload = payloads[name]
            if synchronize:
                original_find = service._appointments.find_overlapping

                def _coordinated_precheck(**kwargs):
                    conflict = original_find(**kwargs)
                    assert conflict is None
                    barrier.wait(timeout=10)
                    return conflict

                service._appointments.find_overlapping = _coordinated_precheck

            def _operation() -> tuple[int, dict]:
                appointment = service.create_appointment(payload, current_user=local_admin)
                return 201, AppointmentPublic.model_validate(appointment).model_dump(mode="json")

            try:
                status_code, body = IdempotencyService(session).run(
                    idempotency_key=keys[name],
                    endpoint=endpoint,
                    request_fingerprint=compute_request_fingerprint(
                        payload.model_dump(mode="json")
                    ),
                    operation=_operation,
                )
                assert status_code == 201
                return body
            except TransactionRetryableError as exc:
                assert (exc.status_code, exc.error_code) == (503, "transaction_retryable")
                assert getattr(exc.__cause__.orig, "sqlstate", None) in {"40P01", "40001", "25P02"}
                assert not session.in_transaction(), "service must roll back before recovery"
                return exc
            except AppointmentOverlapError as exc:
                assert (exc.status_code, exc.error_code) == (409, "appointment_overlap")
                session.rollback()
                return exc
        finally:
            session.close()

    # Future.result propagates unexpected worker errors instead of hiding them.
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = {name: executor.submit(_attempt, name, synchronize=True) for name in payloads}
        results = {name: future.result(timeout=20) for name, future in futures.items()}
    winners = [name for name, outcome in results.items() if isinstance(outcome, dict)]
    losers = [name for name, outcome in results.items() if isinstance(outcome, Exception)]
    assert len(winners) == len(losers) == 1, results
    winner, loser = winners[0], losers[0]
    if isinstance(results[loser], TransactionRetryableError):
        # Caller action after both initial transactions have finished; new session,
        # original key and payload, and no service-level retry.
        recovery = _attempt(loser, synchronize=False)
        assert isinstance(recovery, AppointmentOverlapError)
        assert (recovery.status_code, recovery.error_code) == (409, "appointment_overlap")
    else:
        assert isinstance(results[loser], AppointmentOverlapError)

    with raw_session_factory() as verify:
        booked = verify.scalars(select(Appointment).where(Appointment.doctor_id == doctor.id)).all()
        assert len(booked) == 1
        assert booked[0].status is AppointmentStatus.SCHEDULED
        assert (booked[0].scheduled_start, booked[0].scheduled_end) == (start, end)
        assert str(booked[0].id) == results[winner]["id"]
        audits = verify.scalars(
            select(AuditEvent).where(
                AuditEvent.actor_id == admin.id,
                AuditEvent.action == AuditAction.APPOINTMENT_CREATED.value,
            )
        ).all()
        assert len(audits) == 1
        assert audits[0].entity_id == booked[0].id
        records = verify.scalars(
            select(IdempotencyKey).where(
                IdempotencyKey.endpoint == endpoint,
                IdempotencyKey.idempotency_key.in_(keys.values()),
            )
        ).all()
        assert len(records) == 1
        assert records[0].idempotency_key == keys[winner]
        assert records[0].response_status_code == 201
        assert records[0].response_body == results[winner]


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
        headers=auth_header(admin_user),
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
