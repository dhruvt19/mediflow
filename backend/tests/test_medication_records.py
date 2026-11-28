"""Medication history tests: structured recording, corrections, scoping, and
the patient/encounter/user reference rules."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from app.models.user import User
from tests.conftest import auth_header
from tests.helpers import (
    create_appointment,
    create_encounter,
    create_medication_record,
    create_patient,
    current_version,
)

# --- create -----------------------------------------------------------------


def test_admin_can_record_a_medication(client: TestClient, admin_user: User) -> None:
    patient = create_patient(client, auth_header(admin_user))

    body = create_medication_record(client, auth_header(admin_user), patient_id=patient["id"])

    assert body["name"] == "Metformin"
    assert body["strength"] == "500 mg"
    assert body["status"] == "active"
    assert body["patient_id"] == patient["id"]
    assert body["start_date"] == "2026-01-15"
    assert body["end_date"] is None


def test_only_a_medication_name_is_required(client: TestClient, admin_user: User) -> None:
    """A real history entry is frequently partial. Requiring a dose, a route or
    a start date would push staff into inventing them."""

    patient = create_patient(client, auth_header(admin_user))

    response = client.post(
        "/api/v1/medication-records",
        json={"patient_id": patient["id"], "name": "Amlodipine"},
        headers=auth_header(admin_user),
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["name"] == "Amlodipine"
    assert body["dose"] is None
    assert body["start_date"] is None


def test_blank_free_text_is_stored_as_null_not_empty_string(
    client: TestClient, admin_user: User
) -> None:
    """``NULL`` must mean "not recorded" everywhere; an empty string and a
    null are the same fact to a reader but different facts to a query."""

    patient = create_patient(client, auth_header(admin_user))

    body = create_medication_record(
        client, auth_header(admin_user), patient_id=patient["id"], notes="   "
    )

    assert body["notes"] is None


def test_end_before_start_is_rejected(client: TestClient, admin_user: User) -> None:
    patient = create_patient(client, auth_header(admin_user))

    response = client.post(
        "/api/v1/medication-records",
        json={
            "patient_id": patient["id"],
            "name": "Metformin",
            "start_date": "2026-05-01",
            "end_date": "2026-04-01",
        },
        headers=auth_header(admin_user),
    )

    assert response.status_code == 400
    assert response.json()["error_code"] == "invalid_medication_data"


def test_same_day_start_and_end_is_allowed(client: TestClient, admin_user: User) -> None:
    patient = create_patient(client, auth_header(admin_user))

    response = client.post(
        "/api/v1/medication-records",
        json={
            "patient_id": patient["id"],
            "name": "Prednisolone",
            "start_date": "2026-05-01",
            "end_date": "2026-05-01",
        },
        headers=auth_header(admin_user),
    )

    assert response.status_code == 201, response.text


def test_encounter_of_another_patient_is_rejected(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    """A record must not be filed under one patient while carrying another
    patient's encounter id — it would then surface in two charts."""

    patient_a = create_patient(client, auth_header(admin_user))
    patient_b = create_patient(client, auth_header(admin_user))
    encounter_b = create_encounter(
        client,
        auth_header(admin_user),
        patient_id=patient_b["id"],
        assigned_doctor_id=str(doctor_user.id),
    )

    response = client.post(
        "/api/v1/medication-records",
        json={
            "patient_id": patient_a["id"],
            "encounter_id": encounter_b["id"],
            "name": "Metformin",
        },
        headers=auth_header(admin_user),
    )

    assert response.status_code == 400
    assert response.json()["error_code"] == "invalid_encounter_reference"


def test_prescriber_must_be_an_active_user(client: TestClient, admin_user: User) -> None:
    patient = create_patient(client, auth_header(admin_user))

    response = client.post(
        "/api/v1/medication-records",
        json={
            "patient_id": patient["id"],
            "name": "Metformin",
            "prescribed_by_id": str(uuid.uuid4()),
        },
        headers=auth_header(admin_user),
    )

    assert response.status_code == 400
    assert response.json()["error_code"] == "invalid_user_reference"


def test_medication_for_unknown_patient_returns_404(client: TestClient, admin_user: User) -> None:
    response = client.post(
        "/api/v1/medication-records",
        json={"patient_id": str(uuid.uuid4()), "name": "Metformin"},
        headers=auth_header(admin_user),
    )

    assert response.status_code == 404
    assert response.json()["error_code"] == "patient_not_found"


# --- authorization / scoping -------------------------------------------------


def test_doctor_can_record_for_a_patient_they_treat(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))
    create_appointment(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        doctor_id=str(doctor_user.id),
    )

    body = create_medication_record(client, auth_header(doctor_user), patient_id=patient["id"])

    assert body["patient_id"] == patient["id"]


def test_doctor_cannot_record_for_an_unrelated_patient(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))

    response = client.post(
        "/api/v1/medication-records",
        json={"patient_id": patient["id"], "name": "Metformin"},
        headers=auth_header(doctor_user),
    )

    assert response.status_code == 404
    assert response.json()["error_code"] == "patient_not_found"


def test_doctor_cannot_read_another_doctors_medication_record(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))
    record = create_medication_record(client, auth_header(admin_user), patient_id=patient["id"])

    response = client.get(
        f"/api/v1/medication-records/{record['id']}", headers=auth_header(doctor_user)
    )

    assert response.status_code == 404
    assert response.json()["error_code"] == "medication_record_not_found"


def test_list_requires_a_patient_id(client: TestClient, admin_user: User) -> None:
    """Medication history is only meaningful per patient. A global listing
    would need an authorization rule of its own."""

    response = client.get("/api/v1/medication-records", headers=auth_header(admin_user))

    assert response.status_code == 422


def test_list_returns_only_that_patients_records(client: TestClient, admin_user: User) -> None:
    patient_a = create_patient(client, auth_header(admin_user))
    patient_b = create_patient(client, auth_header(admin_user))
    create_medication_record(client, auth_header(admin_user), patient_id=patient_a["id"])
    create_medication_record(
        client, auth_header(admin_user), patient_id=patient_b["id"], name="Ibuprofen"
    )

    response = client.get(
        "/api/v1/medication-records",
        params={"patient_id": patient_a["id"]},
        headers=auth_header(admin_user),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert [item["name"] for item in body["items"]] == ["Metformin"]


def test_list_filters_by_status(client: TestClient, admin_user: User) -> None:
    patient = create_patient(client, auth_header(admin_user))
    create_medication_record(client, auth_header(admin_user), patient_id=patient["id"])
    create_medication_record(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        name="Prednisolone",
        status="stopped",
        start_date="2026-01-01",
        end_date="2026-02-01",
    )

    response = client.get(
        "/api/v1/medication-records",
        params={"patient_id": patient["id"], "medication_status": "active"},
        headers=auth_header(admin_user),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["name"] == "Metformin"


# --- corrections -------------------------------------------------------------


def test_partial_update_leaves_untouched_fields_alone(client: TestClient, admin_user: User) -> None:
    patient = create_patient(client, auth_header(admin_user))
    record = create_medication_record(client, auth_header(admin_user), patient_id=patient["id"])

    response = client.patch(
        f"/api/v1/medication-records/{record['id']}",
        json={
            **{"status": "stopped", "end_date": "2026-06-01"},
            "version": current_version(
                client, f"/api/v1/medication-records/{record['id']}", auth_header(admin_user)
            ),
        },
        headers=auth_header(admin_user),
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "stopped"
    assert body["end_date"] == "2026-06-01"
    # Not sent, so not cleared.
    assert body["name"] == "Metformin"
    assert body["strength"] == "500 mg"
    assert body["start_date"] == "2026-01-15"


def test_explicit_null_clears_a_field(client: TestClient, admin_user: User) -> None:
    patient = create_patient(client, auth_header(admin_user))
    record = create_medication_record(client, auth_header(admin_user), patient_id=patient["id"])

    response = client.patch(
        f"/api/v1/medication-records/{record['id']}",
        json={
            **{"dose": None},
            "version": current_version(
                client, f"/api/v1/medication-records/{record['id']}", auth_header(admin_user)
            ),
        },
        headers=auth_header(admin_user),
    )

    assert response.status_code == 200, response.text
    assert response.json()["dose"] is None
    assert response.json()["strength"] == "500 mg"


def test_a_required_field_cannot_be_cleared(client: TestClient, admin_user: User) -> None:
    """``name`` is the one field the record cannot exist without. An explicit
    null must be a typed 400, not a database constraint failure."""

    patient = create_patient(client, auth_header(admin_user))
    record = create_medication_record(client, auth_header(admin_user), patient_id=patient["id"])

    for payload in ({"name": None}, {"status": None}):
        response = client.patch(
            f"/api/v1/medication-records/{record['id']}",
            json={
                **payload,
                "version": current_version(
                    client, f"/api/v1/medication-records/{record['id']}", auth_header(admin_user)
                ),
            },
            headers=auth_header(admin_user),
        )
        assert response.status_code == 400, payload
        assert response.json()["error_code"] == "invalid_medication_data"


def test_update_is_checked_against_the_merged_dates(client: TestClient, admin_user: User) -> None:
    """A partial update cannot validate its own date pair: the other date is
    already stored. The rule must run against the merged row."""

    patient = create_patient(client, auth_header(admin_user))
    record = create_medication_record(client, auth_header(admin_user), patient_id=patient["id"])

    response = client.patch(
        f"/api/v1/medication-records/{record['id']}",
        json={
            **{"end_date": "2025-01-01"},
            "version": current_version(
                client, f"/api/v1/medication-records/{record['id']}", auth_header(admin_user)
            ),
        },
        headers=auth_header(admin_user),
    )

    assert response.status_code == 400
    assert response.json()["error_code"] == "invalid_medication_data"


def test_restarting_a_medication_stays_on_the_same_record(
    client: TestClient, admin_user: User
) -> None:
    """A restarted medication is one medication in the history, not two."""

    patient = create_patient(client, auth_header(admin_user))
    record = create_medication_record(client, auth_header(admin_user), patient_id=patient["id"])
    client.patch(
        f"/api/v1/medication-records/{record['id']}",
        json={
            **{"status": "stopped", "end_date": "2026-03-01"},
            "version": current_version(
                client, f"/api/v1/medication-records/{record['id']}", auth_header(admin_user)
            ),
        },
        headers=auth_header(admin_user),
    )

    response = client.patch(
        f"/api/v1/medication-records/{record['id']}",
        json={
            **{"status": "active", "end_date": None},
            "version": current_version(
                client, f"/api/v1/medication-records/{record['id']}", auth_header(admin_user)
            ),
        },
        headers=auth_header(admin_user),
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "active"
    assert body["end_date"] is None
    assert body["id"] == record["id"]


# --- rbac --------------------------------------------------------------------


def test_unauthenticated_request_is_rejected(client: TestClient) -> None:
    response = client.get("/api/v1/medication-records", params={"patient_id": str(uuid.uuid4())})

    assert response.status_code == 401
