"""Patient management tests: CRUD, authorization, validation, pagination."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.models.user import User
from tests.conftest import auth_header
from tests.helpers import create_encounter, create_patient, current_version, unique_str

# --- create -----------------------------------------------------------------


def test_admin_can_create_patient(client: TestClient, admin_user: User) -> None:
    body = create_patient(client, auth_header(admin_user))

    assert body["first_name"] == "Jane"
    assert "id" in body
    assert body["email"] is None


def test_doctor_cannot_create_patient(client: TestClient, doctor_user: User) -> None:
    response = client.post(
        "/api/v1/patients",
        json={
            "first_name": "Jane",
            "last_name": "Doe",
            "date_of_birth": "1990-01-01",
            "sex": "female",
            "phone_number": "+1-555-0100",
        },
        headers=auth_header(doctor_user),
    )

    assert response.status_code == 403
    assert response.json()["error_code"] == "permission_denied"


def test_unauthenticated_cannot_create_patient(client: TestClient) -> None:
    response = client.post(
        "/api/v1/patients",
        json={
            "first_name": "Jane",
            "last_name": "Doe",
            "date_of_birth": "1990-01-01",
            "sex": "female",
            "phone_number": "+1-555-0100",
        },
    )

    assert response.status_code == 401


def test_create_patient_rejects_missing_required_fields(
    client: TestClient, admin_user: User
) -> None:
    response = client.post(
        "/api/v1/patients",
        json={"first_name": "Jane"},
        headers=auth_header(admin_user),
    )

    assert response.status_code == 422


def test_create_patient_rejects_future_date_of_birth(client: TestClient, admin_user: User) -> None:
    response = client.post(
        "/api/v1/patients",
        json={
            "first_name": "Jane",
            "last_name": "Doe",
            "date_of_birth": "2999-01-01",
            "sex": "female",
            "phone_number": "+1-555-0100",
        },
        headers=auth_header(admin_user),
    )

    assert response.status_code == 422


def test_create_patient_rejects_invalid_sex_value(client: TestClient, admin_user: User) -> None:
    response = client.post(
        "/api/v1/patients",
        json={
            "first_name": "Jane",
            "last_name": "Doe",
            "date_of_birth": "1990-01-01",
            "sex": "not-a-real-value",
            "phone_number": "+1-555-0100",
        },
        headers=auth_header(admin_user),
    )

    assert response.status_code == 422


def test_create_patient_rejects_invalid_email_format(client: TestClient, admin_user: User) -> None:
    response = client.post(
        "/api/v1/patients",
        json={
            "first_name": "Jane",
            "last_name": "Doe",
            "date_of_birth": "1990-01-01",
            "sex": "female",
            "phone_number": "+1-555-0100",
            "email": "not-an-email",
        },
        headers=auth_header(admin_user),
    )

    assert response.status_code == 422


# --- retrieve / access scoping (IDOR) ---------------------------------------


def test_admin_can_retrieve_patient(client: TestClient, admin_user: User) -> None:
    created = create_patient(client, auth_header(admin_user))

    response = client.get(f"/api/v1/patients/{created['id']}", headers=auth_header(admin_user))

    assert response.status_code == 200
    assert response.json()["id"] == created["id"]


def test_get_nonexistent_patient_returns_404(client: TestClient, admin_user: User) -> None:
    import uuid

    response = client.get(f"/api/v1/patients/{uuid.uuid4()}", headers=auth_header(admin_user))

    assert response.status_code == 404
    assert response.json()["error_code"] == "patient_not_found"


def test_doctor_can_retrieve_patient_with_assigned_encounter(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))
    create_encounter(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        assigned_doctor_id=str(doctor_user.id),
    )

    response = client.get(f"/api/v1/patients/{patient['id']}", headers=auth_header(doctor_user))

    assert response.status_code == 200
    assert response.json()["id"] == patient["id"]


def test_doctor_cannot_retrieve_unrelated_patient_idor(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    """IDOR test (Section 17): a doctor with no encounter for this patient
    must get the same 404 as a nonexistent patient — not a distinguishing
    403 (Section 19 confirmed decision: non-disclosing 404)."""

    patient = create_patient(client, auth_header(admin_user))

    response = client.get(f"/api/v1/patients/{patient['id']}", headers=auth_header(doctor_user))

    assert response.status_code == 404
    assert response.json()["error_code"] == "patient_not_found"


def test_doctor_cannot_list_or_search_patients(client: TestClient, doctor_user: User) -> None:
    response = client.get("/api/v1/patients", headers=auth_header(doctor_user))

    assert response.status_code == 403


# --- update ------------------------------------------------------------------


def test_admin_can_update_patient(client: TestClient, admin_user: User) -> None:
    patient = create_patient(client, auth_header(admin_user))

    response = client.patch(
        f"/api/v1/patients/{patient['id']}",
        json={
            **{
                "first_name": "Janet",
                "last_name": patient["last_name"],
                "date_of_birth": patient["date_of_birth"],
                "sex": patient["sex"],
                "phone_number": "+1-555-9999",
            },
            "version": current_version(
                client, f"/api/v1/patients/{patient['id']}", auth_header(admin_user)
            ),
        },
        headers=auth_header(admin_user),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["first_name"] == "Janet"
    assert body["phone_number"] == "+1-555-9999"


def test_doctor_cannot_update_patient(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))

    response = client.patch(
        f"/api/v1/patients/{patient['id']}",
        json={
            **{
                "first_name": "Janet",
                "last_name": patient["last_name"],
                "date_of_birth": patient["date_of_birth"],
                "sex": patient["sex"],
                "phone_number": "+1-555-9999",
            },
            "version": current_version(
                client, f"/api/v1/patients/{patient['id']}", auth_header(doctor_user)
            ),
        },
        headers=auth_header(doctor_user),
    )

    assert response.status_code == 403


# --- pagination --------------------------------------------------------------


def test_patient_list_pagination_boundaries(client: TestClient, admin_user: User) -> None:
    headers = auth_header(admin_user)
    marker = unique_str("Paginator")
    created_ids = [
        create_patient(client, headers, last_name=f"{marker}-{i}")["id"] for i in range(5)
    ]

    page1 = client.get(
        "/api/v1/patients", params={"search": marker, "limit": 2, "offset": 0}, headers=headers
    )
    page2 = client.get(
        "/api/v1/patients", params={"search": marker, "limit": 2, "offset": 2}, headers=headers
    )
    page3 = client.get(
        "/api/v1/patients", params={"search": marker, "limit": 2, "offset": 4}, headers=headers
    )

    assert page1.status_code == page2.status_code == page3.status_code == 200
    body1, body2, body3 = page1.json(), page2.json(), page3.json()

    assert body1["total"] == body2["total"] == body3["total"] == 5
    assert len(body1["items"]) == 2
    assert len(body2["items"]) == 2
    assert len(body3["items"]) == 1  # last page holds the remainder, no off-by-one

    all_returned_ids = {item["id"] for item in body1["items"] + body2["items"] + body3["items"]}
    assert all_returned_ids == set(created_ids)


def test_patient_search_filters_by_name(client: TestClient, admin_user: User) -> None:
    headers = auth_header(admin_user)
    marker = unique_str("Findme")
    create_patient(client, headers, last_name=marker)
    create_patient(client, headers, last_name=unique_str("Other"))

    response = client.get("/api/v1/patients", params={"search": marker}, headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["last_name"] == marker
