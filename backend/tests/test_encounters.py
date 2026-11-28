"""Encounter management tests: lifecycle, references, access scoping."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from app.models.user import User
from tests.conftest import auth_header
from tests.helpers import create_encounter, create_patient

# --- create -----------------------------------------------------------------


def test_admin_can_create_encounter(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))

    body = create_encounter(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        assigned_doctor_id=str(doctor_user.id),
    )

    assert body["status"] == "scheduled"
    assert body["patient_id"] == patient["id"]
    assert body["assigned_doctor_id"] == str(doctor_user.id)


def test_doctor_cannot_create_encounter(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))

    response = client.post(
        "/api/v1/encounters",
        json={
            "patient_id": patient["id"],
            "assigned_doctor_id": str(doctor_user.id),
            "reason": "Checkup",
        },
        headers=auth_header(doctor_user),
    )

    assert response.status_code == 403


def test_create_encounter_with_nonexistent_patient_returns_404(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    response = client.post(
        "/api/v1/encounters",
        json={
            "patient_id": str(uuid.uuid4()),
            "assigned_doctor_id": str(doctor_user.id),
            "reason": "Checkup",
        },
        headers=auth_header(admin_user),
    )

    assert response.status_code == 404
    assert response.json()["error_code"] == "patient_not_found"


def test_create_encounter_with_nonexistent_doctor_reference_returns_400(
    client: TestClient, admin_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))

    response = client.post(
        "/api/v1/encounters",
        json={
            "patient_id": patient["id"],
            "assigned_doctor_id": str(uuid.uuid4()),
            "reason": "Checkup",
        },
        headers=auth_header(admin_user),
    )

    assert response.status_code == 400
    assert response.json()["error_code"] == "invalid_encounter_reference"


def test_create_encounter_with_admin_as_assigned_doctor_returns_400(
    client: TestClient, admin_user: User
) -> None:
    """The assigned_doctor_id must reference a user with the doctor role —
    an admin id is a structurally valid but semantically invalid reference."""

    patient = create_patient(client, auth_header(admin_user))

    response = client.post(
        "/api/v1/encounters",
        json={
            "patient_id": patient["id"],
            "assigned_doctor_id": str(admin_user.id),
            "reason": "Checkup",
        },
        headers=auth_header(admin_user),
    )

    assert response.status_code == 400
    assert response.json()["error_code"] == "invalid_encounter_reference"


# --- retrieve / access scoping (IDOR, Section 8 + 17) -----------------------


def test_admin_can_retrieve_any_encounter(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))
    encounter = create_encounter(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        assigned_doctor_id=str(doctor_user.id),
    )

    response = client.get(f"/api/v1/encounters/{encounter['id']}", headers=auth_header(admin_user))

    assert response.status_code == 200


def test_assigned_doctor_can_retrieve_own_encounter(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))
    encounter = create_encounter(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        assigned_doctor_id=str(doctor_user.id),
    )

    response = client.get(f"/api/v1/encounters/{encounter['id']}", headers=auth_header(doctor_user))

    assert response.status_code == 200
    assert response.json()["id"] == encounter["id"]


def test_unassigned_doctor_cannot_retrieve_encounter_idor(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    """IDOR test (Section 17): Doctor B (unassigned) requests Doctor A's
    encounter and must get the same 404 as a nonexistent id (Section 19
    confirmed decision)."""

    other_doctor = doctor_user
    patient = create_patient(client, auth_header(admin_user))
    encounter = create_encounter(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        assigned_doctor_id=str(other_doctor.id),
    )

    # Register a second doctor who is NOT assigned to this encounter.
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
    assert register_response.status_code == 201
    login_response = client.post(
        "/api/v1/auth/login",
        data={"username": register_response.json()["email"], "password": "AnotherStrongPass1"},
    )
    assert login_response.status_code == 200
    doctor_b_token = login_response.json()["access_token"]

    response = client.get(
        f"/api/v1/encounters/{encounter['id']}",
        headers={"Authorization": f"Bearer {doctor_b_token}"},
    )

    assert response.status_code == 404
    assert response.json()["error_code"] == "encounter_not_found"


def test_get_nonexistent_encounter_returns_404(client: TestClient, admin_user: User) -> None:
    response = client.get(f"/api/v1/encounters/{uuid.uuid4()}", headers=auth_header(admin_user))

    assert response.status_code == 404
    assert response.json()["error_code"] == "encounter_not_found"


# --- lifecycle ---------------------------------------------------------------


def test_encounter_valid_lifecycle_transitions(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))
    encounter = create_encounter(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        assigned_doctor_id=str(doctor_user.id),
    )

    to_in_progress = client.patch(
        f"/api/v1/encounters/{encounter['id']}/status",
        json={"status": "in_progress"},
        headers=auth_header(doctor_user),
    )
    assert to_in_progress.status_code == 200
    assert to_in_progress.json()["status"] == "in_progress"

    to_completed = client.patch(
        f"/api/v1/encounters/{encounter['id']}/status",
        json={"status": "completed"},
        headers=auth_header(doctor_user),
    )
    assert to_completed.status_code == 200
    assert to_completed.json()["status"] == "completed"


def test_encounter_invalid_transition_is_rejected(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))
    encounter = create_encounter(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        assigned_doctor_id=str(doctor_user.id),
    )

    # scheduled -> completed directly is not an allowed transition.
    response = client.patch(
        f"/api/v1/encounters/{encounter['id']}/status",
        json={"status": "completed"},
        headers=auth_header(doctor_user),
    )

    assert response.status_code == 409
    assert response.json()["error_code"] == "invalid_state_transition"


def test_terminal_encounter_cannot_transition_further(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))
    encounter = create_encounter(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        assigned_doctor_id=str(doctor_user.id),
    )
    client.patch(
        f"/api/v1/encounters/{encounter['id']}/status",
        json={"status": "cancelled"},
        headers=auth_header(doctor_user),
    )

    response = client.patch(
        f"/api/v1/encounters/{encounter['id']}/status",
        json={"status": "in_progress"},
        headers=auth_header(doctor_user),
    )

    assert response.status_code == 409
    assert response.json()["error_code"] == "invalid_state_transition"


def test_list_encounters_is_scoped_for_doctors(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))
    create_encounter(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        assigned_doctor_id=str(doctor_user.id),
    )

    response = client.get("/api/v1/encounters", headers=auth_header(doctor_user))

    assert response.status_code == 200
    body = response.json()
    assert all(item["assigned_doctor_id"] == str(doctor_user.id) for item in body["items"])
