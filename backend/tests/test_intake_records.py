"""Manual intake record tests: CRUD, encounter relationship, authorization."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from app.models.user import User
from tests.conftest import auth_header
from tests.helpers import create_encounter, create_intake, create_patient, current_version


def _make_encounter(client: TestClient, admin_user: User, doctor_user: User) -> dict:
    patient = create_patient(client, auth_header(admin_user))
    return create_encounter(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        assigned_doctor_id=str(doctor_user.id),
    )


# --- create -----------------------------------------------------------------


def test_admin_can_create_intake_record(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _make_encounter(client, admin_user, doctor_user)

    body = create_intake(client, auth_header(admin_user), encounter_id=encounter["id"])

    assert body["encounter_id"] == encounter["id"]
    assert body["validation_status"] == "complete"


def test_doctor_cannot_create_intake_record(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _make_encounter(client, admin_user, doctor_user)

    response = client.post(
        f"/api/v1/encounters/{encounter['id']}/intake-records",
        json={"structured_fields": {"chief_complaint": "Cough"}},
        headers=auth_header(doctor_user),
    )

    assert response.status_code == 403


def test_intake_record_missing_required_field_is_incomplete(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _make_encounter(client, admin_user, doctor_user)

    body = create_intake(
        client,
        auth_header(admin_user),
        encounter_id=encounter["id"],
        structured_fields={"allergies": "Peanuts"},
    )

    assert body["validation_status"] == "incomplete"


def test_intake_record_empty_required_field_is_incomplete(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _make_encounter(client, admin_user, doctor_user)

    body = create_intake(
        client,
        auth_header(admin_user),
        encounter_id=encounter["id"],
        structured_fields={"chief_complaint": "   "},
    )

    assert body["validation_status"] == "incomplete"


def test_create_intake_rejects_empty_structured_fields(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _make_encounter(client, admin_user, doctor_user)

    response = client.post(
        f"/api/v1/encounters/{encounter['id']}/intake-records",
        json={"structured_fields": {}},
        headers=auth_header(admin_user),
    )

    assert response.status_code == 422


def test_create_intake_for_completed_encounter_is_rejected(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _make_encounter(client, admin_user, doctor_user)
    client.patch(
        f"/api/v1/encounters/{encounter['id']}/status",
        json={"status": "in_progress"},
        headers=auth_header(doctor_user),
    )
    client.patch(
        f"/api/v1/encounters/{encounter['id']}/status",
        json={"status": "completed"},
        headers=auth_header(doctor_user),
    )

    response = client.post(
        f"/api/v1/encounters/{encounter['id']}/intake-records",
        json={"structured_fields": {"chief_complaint": "Cough"}},
        headers=auth_header(admin_user),
    )

    assert response.status_code == 409
    assert response.json()["error_code"] == "invalid_state_transition"


# --- retrieve / update / scoping ---------------------------------------------


def test_get_intake_record(client: TestClient, admin_user: User, doctor_user: User) -> None:
    encounter = _make_encounter(client, admin_user, doctor_user)
    intake = create_intake(client, auth_header(admin_user), encounter_id=encounter["id"])

    response = client.get(
        f"/api/v1/encounters/{encounter['id']}/intake-records/{intake['id']}",
        headers=auth_header(doctor_user),
    )

    assert response.status_code == 200
    assert response.json()["id"] == intake["id"]


def test_get_intake_record_wrong_encounter_returns_404(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter_a = _make_encounter(client, admin_user, doctor_user)
    encounter_b = _make_encounter(client, admin_user, doctor_user)
    intake = create_intake(client, auth_header(admin_user), encounter_id=encounter_a["id"])

    response = client.get(
        f"/api/v1/encounters/{encounter_b['id']}/intake-records/{intake['id']}",
        headers=auth_header(admin_user),
    )

    assert response.status_code == 404
    assert response.json()["error_code"] == "intake_record_not_found"


def test_unassigned_doctor_cannot_access_intake_idor(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _make_encounter(client, admin_user, doctor_user)
    intake = create_intake(client, auth_header(admin_user), encounter_id=encounter["id"])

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
    token = login_response.json()["access_token"]

    response = client.get(
        f"/api/v1/encounters/{encounter['id']}/intake-records/{intake['id']}",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 404
    assert response.json()["error_code"] == "encounter_not_found"


def test_admin_can_update_intake_record(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _make_encounter(client, admin_user, doctor_user)
    intake = create_intake(client, auth_header(admin_user), encounter_id=encounter["id"])

    response = client.patch(
        f"/api/v1/encounters/{encounter['id']}/intake-records/{intake['id']}",
        json={
            **{"structured_fields": {"chief_complaint": "Updated complaint"}},
            "version": current_version(
                client,
                f"/api/v1/encounters/{encounter['id']}/intake-records/{intake['id']}",
                auth_header(admin_user),
            ),
        },
        headers=auth_header(admin_user),
    )

    assert response.status_code == 200
    assert response.json()["structured_fields"]["chief_complaint"] == "Updated complaint"


def test_doctor_cannot_update_intake_record(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _make_encounter(client, admin_user, doctor_user)
    intake = create_intake(client, auth_header(admin_user), encounter_id=encounter["id"])

    response = client.patch(
        f"/api/v1/encounters/{encounter['id']}/intake-records/{intake['id']}",
        json={
            **{"structured_fields": {"chief_complaint": "Updated"}},
            "version": current_version(
                client,
                f"/api/v1/encounters/{encounter['id']}/intake-records/{intake['id']}",
                auth_header(doctor_user),
            ),
        },
        headers=auth_header(doctor_user),
    )

    assert response.status_code == 403
