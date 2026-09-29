"""Idempotency tests (Phase 2 spec Section 18).

Covers both the sequential case (a retried request must not create a
duplicate side effect) and — the test that actually exercises the DB-level
UNIQUE constraint rather than an application-level check-then-insert race
— concurrent duplicate requests hitting the same idempotency key at the
same time.
"""

from __future__ import annotations

import threading
import uuid
from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models.enums import UserRole
from app.models.patient import Patient
from app.models.user import User
from app.services.idempotency_service import IdempotencyService
from tests.conftest import auth_header
from tests.raw_factories import make_user

# --- sequential duplicate requests -------------------------------------------


def test_duplicate_sequential_request_does_not_create_a_second_patient(
    client: TestClient, admin_user: User
) -> None:
    headers = {**auth_header(admin_user), "Idempotency-Key": str(uuid.uuid4())}
    payload = {
        "first_name": "Once",
        "last_name": f"Only-{uuid.uuid4().hex[:6]}",
        "date_of_birth": "1990-01-01",
        "sex": "female",
        "phone_number": "+1-555-0100",
    }

    first = client.post("/api/v1/patients", json=payload, headers=headers)
    second = client.post("/api/v1/patients", json=payload, headers=headers)

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["id"] == second.json()["id"]

    listing = client.get(
        "/api/v1/patients", params={"search": payload["last_name"]}, headers=auth_header(admin_user)
    )
    assert listing.json()["total"] == 1


def test_reusing_idempotency_key_with_different_payload_is_rejected(
    client: TestClient, admin_user: User
) -> None:
    key = str(uuid.uuid4())
    headers = {**auth_header(admin_user), "Idempotency-Key": key}

    first_payload = {
        "first_name": "First",
        "last_name": f"Payload-{uuid.uuid4().hex[:6]}",
        "date_of_birth": "1990-01-01",
        "sex": "female",
        "phone_number": "+1-555-0100",
    }
    second_payload = {**first_payload, "first_name": "Different"}

    first = client.post("/api/v1/patients", json=first_payload, headers=headers)
    second = client.post("/api/v1/patients", json=second_payload, headers=headers)

    assert first.status_code == 201
    assert second.status_code == 409
    assert second.json()["error_code"] == "idempotency_key_reused"


def test_requests_without_idempotency_key_are_not_deduplicated(
    client: TestClient, admin_user: User
) -> None:
    """Without a key, two requests are two requests.

    NOTE (Phase 11A closure): the two registrations deliberately use distinct
    identities. Creating the *same* person twice is now refused outright by
    ``PatientService.create_patient`` (see
    ``test_identical_registration_is_refused_as_a_duplicate``), so an identical
    payload would no longer be a valid vehicle for "the server does not
    deduplicate". The assertion - two unkeyed requests produce two independent
    rows - is unchanged.
    """

    first_payload = {
        "first_name": "NoKey",
        "last_name": f"Dup-{uuid.uuid4().hex[:6]}",
        "date_of_birth": "1990-01-01",
        "sex": "female",
        "phone_number": "+1-555-0100",
    }
    second_payload = {
        **first_payload,
        "last_name": f"Dup-{uuid.uuid4().hex[:6]}",
        "phone_number": "+1-555-0101",
    }

    first = client.post("/api/v1/patients", json=first_payload, headers=auth_header(admin_user))
    second = client.post("/api/v1/patients", json=second_payload, headers=auth_header(admin_user))

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["id"] != second.json()["id"]


def test_identical_registration_is_refused_as_a_duplicate(
    client: TestClient, admin_user: User
) -> None:
    """The same person may not be registered twice through the patients API.

    Phase 11A closure item 3: this endpoint is now serialized and guarded by
    the same canonical-identity rule as the intake registration path, so an
    identical registration is a 409 rather than a second patient row.
    """

    payload = {
        "first_name": "Dup",
        "last_name": f"Dup-{uuid.uuid4().hex[:6]}",
        "date_of_birth": "1990-01-01",
        "sex": "female",
        "phone_number": "+1-555-0100",
    }

    first = client.post("/api/v1/patients", json=payload, headers=auth_header(admin_user))
    second = client.post("/api/v1/patients", json=payload, headers=auth_header(admin_user))

    assert first.status_code == 201
    assert second.status_code == 409
    assert second.json()["error_code"] == "duplicate_patient"


def test_relative_sharing_a_household_phone_is_not_a_duplicate(
    client: TestClient, admin_user: User
) -> None:
    """A shared phone is not proof of a shared identity.

    Only a confirmed duplicate - strong identifier *and* demographic identity
    agreeing - may block registration. Two people at the same address must
    both be registrable.
    """

    shared_phone = "+1-555-0199"
    surname = f"House-{uuid.uuid4().hex[:6]}"
    first = client.post(
        "/api/v1/patients",
        json={
            "first_name": "Ann",
            "last_name": surname,
            "date_of_birth": "1970-01-01",
            "sex": "female",
            "phone_number": shared_phone,
        },
        headers=auth_header(admin_user),
    )
    second = client.post(
        "/api/v1/patients",
        json={
            "first_name": "Bob",
            "last_name": surname,
            "date_of_birth": "1995-06-15",
            "sex": "male",
            "phone_number": shared_phone,
        },
        headers=auth_header(admin_user),
    )

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["id"] != second.json()["id"]


# --- concurrent duplicate requests (the test that exercises the DB-level ----
# --- UNIQUE constraint, not just an application-level check) ---------------


def test_concurrent_duplicate_requests_create_the_patient_at_most_once(
    raw_session_factory,
) -> None:
    """Two threads submit the SAME idempotency key + endpoint + payload at
    the same time, each on its own database connection. The
    ``(idempotency_key, endpoint)`` UNIQUE constraint (Section 18) must
    ensure the underlying ``operation`` (patient creation) executes at
    most once — never two independent successes creating two patients."""

    setup_session = raw_session_factory()
    admin = make_user(setup_session, role=UserRole.ADMIN)
    admin_id = admin.id
    setup_session.close()

    idempotency_key = str(uuid.uuid4())
    endpoint = "POST /api/v1/patients"
    payload = {
        "first_name": "Concurrent",
        "last_name": f"Duplicate-{uuid.uuid4().hex[:6]}",
        "date_of_birth": "1990-01-01",
    }

    from app.repositories.patient_repository import PatientRepository
    from app.services.idempotency_service import compute_request_fingerprint

    fingerprint = compute_request_fingerprint(payload)
    barrier = threading.Barrier(2)
    results: dict[str, object] = {}

    def _attempt(name: str) -> None:
        session = raw_session_factory()
        try:
            service = IdempotencyService(session)

            def _operation() -> tuple[int, dict]:
                patient = PatientRepository(session).create(
                    first_name=payload["first_name"],
                    last_name=payload["last_name"],
                    date_of_birth=date(1990, 1, 1),
                    sex="unspecified",
                    phone_number="+1-555-0100",
                    email=None,
                    address=None,
                    created_by_id=admin_id,
                )
                return 201, {"id": str(patient.id)}

            barrier.wait()
            status_code, body = service.run(
                idempotency_key=idempotency_key,
                endpoint=endpoint,
                request_fingerprint=fingerprint,
                operation=_operation,
            )
            results[name] = (status_code, body)
        except Exception as exc:  # noqa: BLE001
            session.rollback()
            results[name] = exc
        finally:
            session.close()

    thread_a = threading.Thread(target=_attempt, args=("a",))
    thread_b = threading.Thread(target=_attempt, args=("b",))
    thread_a.start()
    thread_b.start()
    thread_a.join(timeout=10)
    thread_b.join(timeout=10)

    verify_session = raw_session_factory()
    created_patients = (
        verify_session.execute(select(Patient).where(Patient.last_name == payload["last_name"]))
        .scalars()
        .all()
    )

    # The DB-level UNIQUE constraint guarantees this regardless of thread
    # scheduling: the operation ran at most once.
    assert len(created_patients) == 1

    # Both callers must end up with a consistent outcome: either the same
    # stored (status, body), or a clean "retry" signal — never a second,
    # independently-succeeded creation.
    outcomes = list(results.values())
    tuple_outcomes = [o for o in outcomes if isinstance(o, tuple)]
    error_outcomes = [o for o in outcomes if not isinstance(o, tuple)]

    assert len(tuple_outcomes) >= 1, f"at least one caller must succeed: {results}"
    first_status, first_body = tuple_outcomes[0]
    assert first_status == 201
    for status_code, body in tuple_outcomes[1:]:
        assert (status_code, body) == (first_status, first_body)
    for error in error_outcomes:
        assert type(error).__name__ == "IdempotencyKeyReplayInProgressError"
