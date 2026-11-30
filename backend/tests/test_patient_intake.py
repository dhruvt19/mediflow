"""Phase 11A integration tests: the appointment/patient-intake workflow.

Covers the four workflows from the specification end to end through the API:
new patient, returning patient, ambiguous match with human resolution, and
LLM-unavailable safe fallback.

RBAC note: patient identification and patient creation/update are
administrative capabilities in this codebase (the same boundary as
``PatientService.create_patient``), so those steps run as ``admin_user``.
"""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from app.models.user import User
from tests.conftest import auth_header
from tests.helpers import create_encounter, create_patient, unique_str

BASE = "/api/v1/patient-intake"

# Identity used by these tests. It is unique to this test *run* on purpose:
# identity resolution is global, and other suites commit patient rows with
# fixed phone numbers (e.g. tests/test_idempotency.py). A fixed identity here
# would make those leftovers look like ambiguous candidates.
_TAG = unique_str("Intake")
_PHONE = f"+1-555-{uuid.uuid4().int % 10**8:08d}"

DEMOGRAPHICS = {
    "first_name": "Jane",
    "last_name": _TAG,
    "date_of_birth": "1990-01-01",
    "sex": "female",
    "phone_number": _PHONE,
    "email": None,
    "address": None,
}

SYMPTOMS = {
    "chief_concern": "Headache for three days",
    "symptoms": [
        {
            "name": "headache",
            "description": "I've had a headache for three days.",
            "onset": "three days ago",
            "duration": "3 days",
            "severity": None,
            "patient_stated_associated_symptoms": [],
            "patient_stated_concerns": [],
        }
    ],
}


def identity_payload(**overrides: object) -> dict:
    identity = {
        "first_name": "Jane",
        "last_name": _TAG,
        "date_of_birth": "1990-01-01",
        "phone_number": _PHONE,
    }
    identity.update(overrides)
    return {"identity": identity}


def answer_all(client: TestClient, headers: dict, session_id: str) -> dict:
    """Drive the progressive-questioning loop to its natural end."""

    for _ in range(16):
        response = client.post(f"{BASE}/{session_id}/next-question", headers=headers)
        assert response.status_code == 200, response.text
        view = response.json()
        question = view["state"]["current_question"]
        if question is None:
            return view
        response = client.post(
            f"{BASE}/{session_id}/answers",
            json={"answer": {"question_id": question["question_id"], "answer_text": "No."}},
            headers=headers,
        )
        assert response.status_code == 200, response.text
    raise AssertionError("progressive questioning did not terminate")


def start_session(client: TestClient, headers: dict, **overrides: object) -> str:
    response = client.post(
        f"{BASE}",
        json={**identity_payload(**overrides), "reason_for_visit": "Headache"},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()["state"]["session_id"]


# --- new-patient workflow ---------------------------------------------------


def test_new_patient_workflow_end_to_end(client: TestClient, admin_user: User) -> None:
    headers = auth_header(admin_user)

    identify = client.post(f"{BASE}/identify", json=identity_payload(), headers=headers)
    assert identify.status_code == 200, identify.text
    assert identify.json()["match"]["status"] == "new"

    started = client.post(
        f"{BASE}", json={**identity_payload(), "reason_for_visit": "Headache"}, headers=headers
    )
    assert started.status_code == 201, started.text
    session_id = started.json()["state"]["session_id"]
    assert started.json()["status"] == "needs_demographics"

    demographics = client.post(
        f"{BASE}/{session_id}/demographics", json=DEMOGRAPHICS, headers=headers
    )
    assert demographics.status_code == 200, demographics.text
    assert demographics.json()["status"] == "needs_symptoms"

    symptoms = client.post(f"{BASE}/{session_id}/symptoms", json=SYMPTOMS, headers=headers)
    assert symptoms.status_code == 200, symptoms.text
    assert symptoms.json()["status"] == "questioning"

    final = answer_all(client, headers, session_id)
    assert final["status"] == "ready_for_review"

    completed = client.post(f"{BASE}/{session_id}/complete", headers=headers)
    assert completed.status_code == 200, completed.text
    assert completed.json()["status"] == "completed"
    assert completed.json()["state"]["completion_status"] == "completed"
    assert completed.json()["state"]["patient_id"] is not None


def test_new_patient_without_demographics_is_not_created(
    client: TestClient, admin_user: User
) -> None:
    headers = auth_header(admin_user)
    session_id = start_session(client, headers)

    state = client.get(f"{BASE}/{session_id}", headers=headers).json()
    assert state["status"] == "needs_demographics"
    assert state["state"]["patient_id"] is None


# --- returning-patient workflow ---------------------------------------------


def test_returning_patient_workflow_end_to_end(
    client: TestClient, admin_user: User, doctor_user: User, db_session
) -> None:
    created = create_patient(client, auth_header(admin_user), **DEMOGRAPHICS)
    create_encounter(
        client,
        auth_header(admin_user),
        patient_id=created["id"],
        assigned_doctor_id=str(doctor_user.id),
    )
    headers = auth_header(admin_user)

    identify = client.post(f"{BASE}/identify", json=identity_payload(), headers=headers)
    assert identify.json()["match"]["status"] == "matched"

    started = client.post(
        f"{BASE}",
        json={
            **identity_payload(),
            "reason_for_visit": "Follow-up headache",
            "resolved_patient_id": created["id"],
        },
        headers=headers,
    )
    assert started.status_code == 201, started.text
    session_id = started.json()["state"]["session_id"]
    assert started.json()["status"] == "needs_symptoms"

    history = client.get(f"{BASE}/{session_id}/history", headers=headers)
    assert history.status_code == 200, history.text
    assert history.json()["patient_id"] == created["id"]
    # AUD-007 follow-up: the history read is now committed, not silently dropped.
    from sqlalchemy import select

    from app.models.audit_event import AuditEvent
    from app.models.enums import AuditAction

    db_session.rollback()
    accessed = db_session.scalars(
        select(AuditEvent).where(
            AuditEvent.action == AuditAction.PATIENT_HISTORY_ACCESSED.value,
            AuditEvent.entity_id == uuid.UUID(created["id"]),
        )
    ).all()
    assert len(accessed) == 1

    symptoms = client.post(f"{BASE}/{session_id}/symptoms", json=SYMPTOMS, headers=headers)
    assert symptoms.status_code == 200, symptoms.text

    final = answer_all(client, headers, session_id)
    assert final["status"] == "ready_for_review"

    completed = client.post(f"{BASE}/{session_id}/complete", headers=headers)
    assert completed.json()["status"] == "completed"


def test_returning_patient_requires_resolved_id(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    created = create_patient(client, auth_header(admin_user), **DEMOGRAPHICS)
    create_encounter(
        client,
        auth_header(admin_user),
        patient_id=created["id"],
        assigned_doctor_id=str(doctor_user.id),
    )
    response = client.post(
        f"{BASE}",
        json={**identity_payload(), "reason_for_visit": "Follow-up"},
        headers=auth_header(admin_user),
    )

    assert response.status_code == 409
    assert response.json()["error_code"] == "invalid_intake_state"


def test_matched_payload_from_the_ui_starts_a_returning_intake(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    """Regression for P0-2.

    The UI must send the matched candidate's id for a ``matched`` result. This
    test asserts the exact payload shape ``IntakeStartForm`` produces so the
    product path is covered, not just the service.
    """

    created = create_patient(client, auth_header(admin_user), **DEMOGRAPHICS)
    create_encounter(
        client,
        auth_header(admin_user),
        patient_id=created["id"],
        assigned_doctor_id=str(doctor_user.id),
    )
    headers = auth_header(admin_user)

    identify = client.post(f"{BASE}/identify", json=identity_payload(), headers=headers)
    match = identify.json()["match"]
    assert match["status"] == "matched"
    assert match["candidates"], "a matched result must carry the matched candidate"

    # Exactly what PatientIdentityPanel sends for match.status === "matched".
    resolved_patient_id = match["candidates"][0]["patient_id"]
    payload = {
        **identity_payload(),
        "reason_for_visit": "Follow-up headache",
        "resolved_patient_id": resolved_patient_id,
    }
    started = client.post(f"{BASE}", json=payload, headers=headers)

    assert started.status_code == 201, started.text
    body = started.json()
    assert body["status"] == "needs_symptoms"
    assert body["state"]["patient_id"] == created["id"]
    assert body["state"]["flow"] == "returning_patient"


# --- ambiguous workflow -----------------------------------------------------


def test_ambiguous_match_blocks_until_a_human_resolves_it(
    client: TestClient, admin_user: User
) -> None:
    shared_last_name = unique_str("Doe")
    first = create_patient(
        client,
        auth_header(admin_user),
        last_name=shared_last_name,
        phone_number="+1-555-0100",
    )
    create_patient(
        client,
        auth_header(admin_user),
        last_name=shared_last_name,
        phone_number="+1-555-0101",
    )

    headers = auth_header(admin_user)
    probe = identity_payload(last_name=shared_last_name, phone_number="+1-555-9999")
    identify = client.post(f"{BASE}/identify", json=probe, headers=headers)
    assert identify.json()["match"]["status"] == "ambiguous"

    blocked = client.post(
        f"{BASE}", json={**probe, "reason_for_visit": "Headache"}, headers=headers
    )
    assert blocked.status_code == 409
    assert blocked.json()["error_code"] == "ambiguous_patient_match"

    resolved = client.post(
        f"{BASE}",
        json={**probe, "reason_for_visit": "Headache", "resolved_patient_id": first["id"]},
        headers=headers,
    )
    assert resolved.status_code == 201, resolved.text
    assert resolved.json()["state"]["patient_id"] == first["id"]


# --- demographics -----------------------------------------------------------


def test_demographics_missing_required_field_is_rejected(
    client: TestClient, admin_user: User
) -> None:
    headers = auth_header(admin_user)
    session_id = start_session(client, headers)

    response = client.post(
        f"{BASE}/{session_id}/demographics",
        json={**DEMOGRAPHICS, "phone_number": ""},
        headers=headers,
    )
    assert response.status_code == 422


def test_new_patient_demographics_are_reported_as_newly_supplied(
    client: TestClient, admin_user: User
) -> None:
    headers = auth_header(admin_user)
    session_id = start_session(client, headers)

    response = client.post(f"{BASE}/{session_id}/demographics", json=DEMOGRAPHICS, headers=headers)
    assert response.status_code == 200, response.text

    review = response.json()["demographics_review"]
    assert set(review["newly_supplied"]) >= {"first_name", "last_name", "phone_number"}
    assert review["updated"] == {}
    assert review["missing"] == []


def test_returning_patient_demographics_review_reports_updates(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    created = create_patient(client, auth_header(admin_user), **DEMOGRAPHICS)
    create_encounter(
        client,
        auth_header(admin_user),
        patient_id=created["id"],
        assigned_doctor_id=str(doctor_user.id),
    )
    headers = auth_header(admin_user)
    started = client.post(
        f"{BASE}",
        json={
            **identity_payload(),
            "reason_for_visit": "Follow-up",
            "resolved_patient_id": created["id"],
        },
        headers=headers,
    )
    session_id = started.json()["state"]["session_id"]

    response = client.post(
        f"{BASE}/{session_id}/demographics",
        json={**DEMOGRAPHICS, "phone_number": "+1-555-0199", "address": "1 Test Street"},
        headers=headers,
    )
    assert response.status_code == 200, response.text

    review = response.json()["demographics_review"]
    assert review["updated"]["phone_number"] == [DEMOGRAPHICS["phone_number"], "+1-555-0199"]
    assert "address" in review["newly_supplied"]
    assert "first_name" not in review["newly_supplied"]
    # A demographics correction never moves the interview backwards.
    assert response.json()["status"] == "needs_symptoms"


# --- failure workflow -------------------------------------------------------


def test_llm_unavailable_degrades_to_deterministic_questioning(
    client: TestClient, admin_user: User
) -> None:
    headers = auth_header(admin_user)
    session_id = start_session(client, headers)
    client.post(f"{BASE}/{session_id}/demographics", json=DEMOGRAPHICS, headers=headers)
    client.post(f"{BASE}/{session_id}/symptoms", json=SYMPTOMS, headers=headers)

    asked: list[str] = []
    for _ in range(16):
        response = client.post(f"{BASE}/{session_id}/next-question", headers=headers)
        view = response.json()
        question = view["state"]["current_question"]
        if question is None:
            break
        assert question["source"] == "deterministic"
        asked.append(question["question_id"])
        client.post(
            f"{BASE}/{session_id}/answers",
            json={"answer": {"question_id": question["question_id"], "answer_text": "No."}},
            headers=headers,
        )

    assert len(asked) == len(set(asked)), "a question must never be repeated"
    assert asked, "the interview must still progress without an LLM"
