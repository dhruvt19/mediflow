"""API-level integration tests covering the complete Phase 2 manual
workflow end to end (spec Sections 26 and 35):

    Patient -> Encounter -> Intake -> Clinical Document -> Pending Review
        -> Doctor Review -> Finalize / Reject -> Audit Trail

Also covers the rejection path, an invalid state transition, unauthorized
access, and a duplicate/idempotent request — all through the real HTTP API
surface (Next.js's contract with FastAPI), not by calling services
directly.
"""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from app.models.user import User
from tests.conftest import auth_header


def test_full_core_workflow_create_patient_through_finalize_with_audit_trail(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    admin_headers = auth_header(admin_user)
    doctor_headers = auth_header(doctor_user)

    # 1. Create patient.
    patient_response = client.post(
        "/api/v1/patients",
        json={
            "first_name": "Integration",
            "last_name": f"Workflow-{uuid.uuid4().hex[:6]}",
            "date_of_birth": "1985-05-05",
            "sex": "other",
            "phone_number": "+1-555-0111",
        },
        headers=admin_headers,
    )
    assert patient_response.status_code == 201
    patient = patient_response.json()

    # 2. Create encounter for that patient, assigned to the doctor.
    encounter_response = client.post(
        "/api/v1/encounters",
        json={
            "patient_id": patient["id"],
            "assigned_doctor_id": str(doctor_user.id),
            "reason": "Annual physical",
        },
        headers=admin_headers,
    )
    assert encounter_response.status_code == 201
    encounter = encounter_response.json()
    assert encounter["status"] == "scheduled"

    # Move the encounter into progress (a realistic pre-condition for
    # recording intake/documents).
    in_progress_response = client.patch(
        f"/api/v1/encounters/{encounter['id']}/status",
        json={"status": "in_progress"},
        headers=doctor_headers,
    )
    assert in_progress_response.status_code == 200

    # 3. Record manual intake information.
    intake_response = client.post(
        f"/api/v1/encounters/{encounter['id']}/intake-records",
        json={
            "structured_fields": {
                "chief_complaint": "Annual checkup",
                "allergies": "None known",
                "current_medications": "None",
            }
        },
        headers=admin_headers,
    )
    assert intake_response.status_code == 201
    intake = intake_response.json()
    assert intake["validation_status"] == "complete"

    # 4. Create a manual clinical document.
    document_response = client.post(
        f"/api/v1/encounters/{encounter['id']}/clinical-documents",
        json={
            "document_type": "soap_note",
            "content": "Subjective: no complaints. Objective: vitals normal.",
        },
        headers=doctor_headers,
    )
    assert document_response.status_code == 201
    document = document_response.json()
    assert document["status"] == "drafted"

    # 5. Submit it for review.
    submit_response = client.post(
        f"/api/v1/clinical-documents/{document['id']}/submit",
        json={"version": document["version"]},
        headers=doctor_headers,
    )
    assert submit_response.status_code == 200
    submitted = submit_response.json()
    assert submitted["status"] == "pending_review"

    # 6. An authorized doctor reviews it (retrieval represents "review").
    review_response = client.get(
        f"/api/v1/clinical-documents/{document['id']}", headers=doctor_headers
    )
    assert review_response.status_code == 200
    assert review_response.json()["status"] == "pending_review"

    # 7. Finalize it.
    finalize_response = client.post(
        f"/api/v1/clinical-documents/{document['id']}/finalize",
        json={"version": submitted["version"]},
        headers=doctor_headers,
    )
    assert finalize_response.status_code == 200
    finalized = finalize_response.json()
    assert finalized["status"] == "finalized"
    assert finalized["reviewed_by_id"] == str(doctor_user.id)

    # 8. View the resulting document state.
    final_state_response = client.get(
        f"/api/v1/clinical-documents/{document['id']}", headers=admin_headers
    )
    assert final_state_response.status_code == 200
    assert final_state_response.json()["status"] == "finalized"

    # 9. View the corresponding audit trail for this document.
    audit_response = client.get(
        "/api/v1/audit-events",
        params={"entity_type": "clinical_document", "entity_id": document["id"]},
        headers=admin_headers,
    )
    assert audit_response.status_code == 200
    audit_body = audit_response.json()
    audit_actions = {event["action"] for event in audit_body["items"]}
    assert {
        "clinical_document.created",
        "clinical_document.submitted_for_review",
        "clinical_document.finalized",
    }.issubset(audit_actions)


def test_workflow_rejection_path(client: TestClient, admin_user: User, doctor_user: User) -> None:
    admin_headers = auth_header(admin_user)
    doctor_headers = auth_header(doctor_user)

    patient = client.post(
        "/api/v1/patients",
        json={
            "first_name": "Reject",
            "last_name": f"Path-{uuid.uuid4().hex[:6]}",
            "date_of_birth": "1985-05-05",
            "sex": "male",
            "phone_number": "+1-555-0112",
        },
        headers=admin_headers,
    ).json()
    encounter = client.post(
        "/api/v1/encounters",
        json={
            "patient_id": patient["id"],
            "assigned_doctor_id": str(doctor_user.id),
            "reason": "Follow-up",
        },
        headers=admin_headers,
    ).json()
    document = client.post(
        f"/api/v1/encounters/{encounter['id']}/clinical-documents",
        json={"document_type": "soap_note", "content": "Incomplete note."},
        headers=doctor_headers,
    ).json()
    submitted = client.post(
        f"/api/v1/clinical-documents/{document['id']}/submit",
        json={"version": document["version"]},
        headers=doctor_headers,
    ).json()

    rejected_response = client.post(
        f"/api/v1/clinical-documents/{document['id']}/reject",
        json={"version": submitted["version"], "reason": "Missing physical exam findings."},
        headers=doctor_headers,
    )
    assert rejected_response.status_code == 200
    rejected = rejected_response.json()
    assert rejected["status"] == "rejected"
    assert rejected["rejection_reason"] == "Missing physical exam findings."

    # rejected -> drafted re-entry (confirmed Phase 2 decision: unlimited).
    reopened_response = client.post(
        f"/api/v1/clinical-documents/{document['id']}/reopen",
        json={"version": rejected["version"]},
        headers=doctor_headers,
    )
    assert reopened_response.status_code == 200
    assert reopened_response.json()["status"] == "drafted"
    assert reopened_response.json()["rejection_reason"] is None

    audit_response = client.get(
        "/api/v1/audit-events",
        params={"entity_type": "clinical_document", "entity_id": document["id"]},
        headers=admin_headers,
    )
    audit_actions = {event["action"] for event in audit_response.json()["items"]}
    assert "clinical_document.rejected" in audit_actions
    assert "clinical_document.reopened" in audit_actions


def test_workflow_rejects_invalid_state_transition(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    admin_headers = auth_header(admin_user)
    doctor_headers = auth_header(doctor_user)

    patient = client.post(
        "/api/v1/patients",
        json={
            "first_name": "Invalid",
            "last_name": f"Transition-{uuid.uuid4().hex[:6]}",
            "date_of_birth": "1985-05-05",
            "sex": "female",
            "phone_number": "+1-555-0113",
        },
        headers=admin_headers,
    ).json()
    encounter = client.post(
        "/api/v1/encounters",
        json={
            "patient_id": patient["id"],
            "assigned_doctor_id": str(doctor_user.id),
            "reason": "Follow-up",
        },
        headers=admin_headers,
    ).json()
    document = client.post(
        f"/api/v1/encounters/{encounter['id']}/clinical-documents",
        json={"document_type": "soap_note", "content": "Draft note."},
        headers=doctor_headers,
    ).json()

    # drafted -> finalized directly is invalid; must go through pending_review.
    response = client.post(
        f"/api/v1/clinical-documents/{document['id']}/finalize",
        json={"version": document["version"]},
        headers=doctor_headers,
    )

    assert response.status_code == 409
    assert response.json()["error_code"] == "invalid_state_transition"


def test_workflow_rejects_unauthorized_access(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    admin_headers = auth_header(admin_user)

    patient = client.post(
        "/api/v1/patients",
        json={
            "first_name": "Unauthorized",
            "last_name": f"Access-{uuid.uuid4().hex[:6]}",
            "date_of_birth": "1985-05-05",
            "sex": "female",
            "phone_number": "+1-555-0114",
        },
        headers=admin_headers,
    ).json()
    encounter = client.post(
        "/api/v1/encounters",
        json={
            "patient_id": patient["id"],
            "assigned_doctor_id": str(doctor_user.id),
            "reason": "Follow-up",
        },
        headers=admin_headers,
    ).json()

    # A second, unrelated doctor must not be able to see this encounter or
    # act on it (IDOR / access-scoping, Sections 8 and 17).
    register_response = client.post(
        "/api/v1/auth/register",
        headers=auth_header(admin_user),
        json={
            "email": f"doctor.outsider.{uuid.uuid4().hex[:8]}@mediflow.example.com",
            "password": "AnotherStrongPass1",
            "full_name": "Dr. Outsider",
            "role": "doctor",
        },
    )
    login_response = client.post(
        "/api/v1/auth/login",
        data={"username": register_response.json()["email"], "password": "AnotherStrongPass1"},
    )
    outsider_headers = {"Authorization": f"Bearer {login_response.json()['access_token']}"}

    response = client.get(f"/api/v1/encounters/{encounter['id']}", headers=outsider_headers)

    assert response.status_code == 404
    assert response.json()["error_code"] == "encounter_not_found"


def test_workflow_duplicate_idempotent_document_submission(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    admin_headers = auth_header(admin_user)
    doctor_headers = auth_header(doctor_user)

    patient = client.post(
        "/api/v1/patients",
        json={
            "first_name": "Idempotent",
            "last_name": f"Submit-{uuid.uuid4().hex[:6]}",
            "date_of_birth": "1985-05-05",
            "sex": "male",
            "phone_number": "+1-555-0115",
        },
        headers=admin_headers,
    ).json()
    encounter = client.post(
        "/api/v1/encounters",
        json={
            "patient_id": patient["id"],
            "assigned_doctor_id": str(doctor_user.id),
            "reason": "Follow-up",
        },
        headers=admin_headers,
    ).json()
    document = client.post(
        f"/api/v1/encounters/{encounter['id']}/clinical-documents",
        json={"document_type": "soap_note", "content": "Draft note."},
        headers=doctor_headers,
    ).json()

    idempotency_key = str(uuid.uuid4())
    submit_headers = {**doctor_headers, "Idempotency-Key": idempotency_key}
    payload = {"version": document["version"]}

    first = client.post(
        f"/api/v1/clinical-documents/{document['id']}/submit", json=payload, headers=submit_headers
    )
    second = client.post(
        f"/api/v1/clinical-documents/{document['id']}/submit", json=payload, headers=submit_headers
    )

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json() == second.json()

    # Exactly one submission audit event, not two.
    audit_response = client.get(
        "/api/v1/audit-events",
        params={"entity_type": "clinical_document", "entity_id": document["id"]},
        headers=admin_headers,
    )
    submit_events = [
        e
        for e in audit_response.json()["items"]
        if e["action"] == "clinical_document.submitted_for_review"
    ]
    assert len(submit_events) == 1
