"""AUD-050 / AUD-045: optimistic concurrency, PATCH semantics and edit ownership."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.exceptions import ConcurrentModificationError
from app.models.enums import UserRole
from app.models.patient import Patient
from app.models.user import User
from app.schemas.patient import PatientUpdate
from app.services.patient_service import PatientService
from tests.conftest import auth_header
from tests.helpers import (
    create_appointment,
    create_counselling_session,
    create_encounter,
    create_intake,
    create_medication_record,
    create_patient,
)
from tests.raw_factories import make_patient, make_user

#: Builds a record and returns its URL and the n-th distinct edit to it.
Arrange = Callable[[TestClient, User, User], tuple[str, Callable[[int], dict]]]


def _patient(client: TestClient, admin: User, _doctor: User):
    patient = create_patient(client, auth_header(admin))
    return f"/api/v1/patients/{patient['id']}", lambda n: {"phone_number": f"+1-555-019{n}"}


def _intake(client: TestClient, admin: User, doctor: User):
    patient = create_patient(client, auth_header(admin))
    encounter = create_encounter(
        client, auth_header(admin), patient_id=patient["id"], assigned_doctor_id=str(doctor.id)
    )
    intake = create_intake(client, auth_header(admin), encounter_id=encounter["id"])
    return (
        f"/api/v1/encounters/{encounter['id']}/intake-records/{intake['id']}",
        lambda n: {"structured_fields": {"chief_complaint": f"Edited complaint {n}"}},
    )


def _medication(client: TestClient, admin: User, _doctor: User):
    patient = create_patient(client, auth_header(admin))
    record = create_medication_record(client, auth_header(admin), patient_id=patient["id"])
    return f"/api/v1/medication-records/{record['id']}", lambda n: {"dose": f"{n} tablets"}


def _counselling(client: TestClient, admin: User, _doctor: User):
    patient = create_patient(client, auth_header(admin))
    session = create_counselling_session(
        client, auth_header(admin), patient_id=patient["id"], counsellor_id=str(admin.id)
    )
    return f"/api/v1/counselling-sessions/{session['id']}", lambda n: {"duration_minutes": 10 + n}


RECORDS: dict[str, Arrange] = {
    "patient": _patient,
    "intake_record": _intake,
    "medication_record": _medication,
    "counselling_session": _counselling,
}


@pytest.mark.parametrize("kind", sorted(RECORDS))
def test_an_edit_against_a_stale_version_is_refused(
    client: TestClient, admin_user: User, doctor_user: User, kind: str
) -> None:
    url, change = RECORDS[kind](client, admin_user, doctor_user)
    headers = auth_header(admin_user)
    assert client.get(url, headers=headers).json()["version"] == 1

    first = client.patch(url, json={**change(1), "version": 1}, headers=headers)
    assert first.status_code == 200, first.text
    assert first.json()["version"] == 2

    # A second editor who opened the form at version 1 must not overwrite it.
    stale = client.patch(url, json={**change(2), "version": 1}, headers=headers)
    assert stale.status_code == 409
    assert stale.json()["error_code"] == "concurrent_modification"

    retried = client.patch(url, json={**change(2), "version": 2}, headers=headers)
    assert retried.status_code == 200
    assert retried.json()["version"] == 3

    # Re-sending what is already stored changes nothing, so the version stays.
    unchanged = client.patch(url, json={**change(2), "version": 3}, headers=headers)
    assert unchanged.status_code == 200
    assert unchanged.json()["version"] == 3


@pytest.mark.parametrize("kind", sorted(RECORDS))
def test_an_edit_without_a_version_is_rejected(
    client: TestClient, admin_user: User, doctor_user: User, kind: str
) -> None:
    url, change = RECORDS[kind](client, admin_user, doctor_user)
    response = client.patch(url, json=change(1), headers=auth_header(admin_user))
    assert response.status_code == 422


def test_a_concurrent_writer_between_check_and_write_gets_a_conflict(raw_session_factory) -> None:
    """Two real connections: the version column catches what the check cannot."""

    with raw_session_factory() as setup:
        admin = make_user(setup, role=UserRole.ADMIN)
        patient = make_patient(setup, created_by_id=admin.id)
        patient_id, admin_id = patient.id, admin.id
    first, second = raw_session_factory(), raw_session_factory()
    try:
        first_admin = first.get(User, admin_id)
        second_admin = second.get(User, admin_id)
        # Both load version 1 before either writes.
        assert first.get(Patient, patient_id).version == second.get(Patient, patient_id).version
        PatientService(first).update_patient(
            patient_id, PatientUpdate(version=1, address="1 First Street"), current_user=first_admin
        )
        first.commit()
        with pytest.raises(ConcurrentModificationError):
            PatientService(second).update_patient(
                patient_id,
                PatientUpdate(version=1, address="2 Second Street"),
                current_user=second_admin,
            )
        second.rollback()
    finally:
        first.close()
        second.close()


# --- PATCH semantics (AUD-045) ---------------------------------------------------


def test_patient_patch_changes_only_what_was_sent(client: TestClient, admin_user: User) -> None:
    created = create_patient(
        client, auth_header(admin_user), email="jane@example.com", address="1 Lane"
    )
    url = f"/api/v1/patients/{created['id']}"

    response = client.patch(
        url, json={"version": 1, "phone_number": "+1-555-0177"}, headers=auth_header(admin_user)
    )

    body = response.json()
    assert response.status_code == 200, response.text
    assert body["phone_number"] == "+1-555-0177"
    assert body["first_name"] == created["first_name"]
    assert body["email"] == "jane@example.com" and body["address"] == "1 Lane"


def test_patient_patch_can_clear_optional_fields_but_not_required_ones(
    client: TestClient, admin_user: User
) -> None:
    created = create_patient(client, auth_header(admin_user), email="jane@example.com")
    url = f"/api/v1/patients/{created['id']}"
    headers = auth_header(admin_user)

    cleared = client.patch(url, json={"version": 1, "email": None}, headers=headers)
    assert cleared.status_code == 200 and cleared.json()["email"] is None

    refused = client.patch(url, json={"version": 2, "last_name": None}, headers=headers)
    assert refused.status_code == 400
    assert refused.json()["error_code"] == "invalid_patient_data"


def test_patient_patch_cannot_turn_one_patient_into_a_duplicate(
    client: TestClient, admin_user: User
) -> None:
    headers = auth_header(admin_user)
    original = create_patient(client, headers, last_name="Original", phone_number="+1-555-0111")
    other = create_patient(client, headers, last_name="Other", phone_number="+1-555-0122")

    response = client.patch(
        f"/api/v1/patients/{other['id']}",
        json={"version": 1, "last_name": "Original", "phone_number": "+1-555-0111"},
        headers=headers,
    )

    assert response.status_code == 409, response.text
    assert original["id"] != other["id"]


# --- edit ownership (AUD-045) -------------------------------------------------------


def test_medication_entries_are_editable_only_by_their_recorder_or_an_admin(
    client: TestClient, admin_user: User, doctor_user: User, db_session: Session
) -> None:
    patient = create_patient(client, auth_header(admin_user))
    create_appointment(
        client, auth_header(admin_user), patient_id=patient["id"], doctor_id=str(doctor_user.id)
    )
    record = create_medication_record(client, auth_header(admin_user), patient_id=patient["id"])
    url = f"/api/v1/medication-records/{record['id']}"

    # The doctor can read the entry (care relationship) ...
    assert client.get(url, headers=auth_header(doctor_user)).status_code == 200
    # ... but may not rewrite another clinician's account of it.
    denied = client.patch(url, json={"version": 1, "dose": "3"}, headers=auth_header(doctor_user))
    assert denied.status_code == 403
    assert denied.json()["error_code"] == "permission_denied"

    own = create_medication_record(client, auth_header(doctor_user), patient_id=patient["id"])
    allowed = client.patch(
        f"/api/v1/medication-records/{own['id']}",
        json={"version": 1, "dose": "3"},
        headers=auth_header(doctor_user),
    )
    assert allowed.status_code == 200, allowed.text
    by_admin = client.patch(
        f"/api/v1/medication-records/{own['id']}",
        json={"version": 2, "dose": "4"},
        headers=auth_header(admin_user),
    )
    assert by_admin.status_code == 200
