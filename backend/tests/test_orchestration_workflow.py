"""Phase 3 integration tests: the full orchestration workflow through the
real HTTP API — start, human-review interrupt, resume (approve/reject),
authorization/IDOR, and audit integration (spec Section 29.2).
"""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from app.models.user import User
from app.orchestration.identifiers import compute_workflow_id
from app.orchestration.runtime import GraphRuntime
from tests.conftest import auth_header
from tests.helpers import create_encounter, create_intake, create_patient


def _ready_encounter(client: TestClient, admin_user: User, doctor_user: User) -> dict:
    """Create a patient + encounter (assigned to ``doctor_user``, moved to
    ``in_progress``) + one complete intake record — the minimum
    precondition for starting a Phase 3 workflow."""

    patient = create_patient(client, auth_header(admin_user))
    encounter = create_encounter(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        assigned_doctor_id=str(doctor_user.id),
    )
    status_response = client.patch(
        f"/api/v1/encounters/{encounter['id']}/status",
        json={"status": "in_progress"},
        headers=auth_header(doctor_user),
    )
    assert status_response.status_code == 200
    create_intake(client, auth_header(admin_user), encounter_id=encounter["id"])
    return encounter


def _register_and_login(
    client: TestClient, admin_headers: dict[str, str], *, role: str
) -> dict[str, str]:
    email = f"{role}.{uuid.uuid4().hex[:8]}@mediflow.example.com"
    register_response = client.post(
        "/api/v1/auth/register",
        headers=admin_headers,
        json={
            "email": email,
            "password": "AnotherStrongPass1",
            "full_name": f"Dr. {role.title()}",
            "role": role,
        },
    )
    assert register_response.status_code == 201, register_response.text
    login_response = client.post(
        "/api/v1/auth/login",
        data={"username": email, "password": "AnotherStrongPass1"},
    )
    return {"Authorization": f"Bearer {login_response.json()['access_token']}"}


# --- start -------------------------------------------------------------------


def test_start_workflow_requires_an_intake_record(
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
        json={"status": "in_progress"},
        headers=auth_header(doctor_user),
    )

    response = client.post(
        "/api/v1/workflows",
        json={"encounter_id": encounter["id"]},
        headers=auth_header(doctor_user),
    )

    assert response.status_code == 404
    assert response.json()["error_code"] == "intake_record_not_found"


def test_start_workflow_rejects_completed_encounter(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    client.patch(
        f"/api/v1/encounters/{encounter['id']}/status",
        json={"status": "completed"},
        headers=auth_header(doctor_user),
    )

    response = client.post(
        "/api/v1/workflows",
        json={"encounter_id": encounter["id"]},
        headers=auth_header(doctor_user),
    )

    assert response.status_code == 409
    assert response.json()["error_code"] == "invalid_state_transition"


def test_start_workflow_reaches_human_review_with_real_agents(
    client: TestClient, admin_user: User, doctor_user: User, _shared_graph_runtime: GraphRuntime
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)

    response = client.post(
        "/api/v1/workflows",
        json={"encounter_id": encounter["id"]},
        headers=auth_header(doctor_user),
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "waiting_for_human_review"
    assert body["current_stage"] == "human_review"
    assert body["pending_review"]["type"] == "human_review_required"
    assert body["pending_review"]["encounter_id"] == encounter["id"]
    assert body["documentation_draft"] is not None
    assert body["documentation_draft"]["document_type"] == "soap_note"
    assert body["clinical_document_id"] is None
    assert body["knowledge_evidence"] is not None

    workflow_id = compute_workflow_id(uuid.UUID(encounter["id"]))
    snapshot = _shared_graph_runtime.get_state(workflow_id=workflow_id)
    records = snapshot.values["records_context"]
    assert records["mock"] is False
    assert records["source"] == "postgresql"
    assert records["encounter_context"]["id"] == encounter["id"]
    assert records["patient_context"] is not None
    assert records["intake_context"] is not None
    assert "content" not in records
    assert snapshot.values["knowledge_context"]["mock"] is False
    assert snapshot.values["documentation_context"]["mock"] is False
    assert snapshot.values["current_stage"] == "human_review"
    assert snapshot.next == ("human_review",)


def test_starting_the_same_encounter_twice_is_a_conflict(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    first = client.post(
        "/api/v1/workflows",
        json={"encounter_id": encounter["id"]},
        headers=auth_header(doctor_user),
    )
    assert first.status_code == 201

    second = client.post(
        "/api/v1/workflows",
        json={"encounter_id": encounter["id"]},
        headers=auth_header(doctor_user),
    )

    assert second.status_code == 409
    assert second.json()["error_code"] == "workflow_already_exists"


def test_starting_workflow_is_idempotent_with_the_same_key(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    key = str(uuid.uuid4())
    headers = {**auth_header(doctor_user), "Idempotency-Key": key}
    payload = {"encounter_id": encounter["id"]}

    first = client.post("/api/v1/workflows", json=payload, headers=headers)
    second = client.post("/api/v1/workflows", json=payload, headers=headers)

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json() == second.json()


# --- lookup by encounter (GET /api/v1/encounters/{id}/workflow) --------------


def test_get_workflow_by_encounter_is_404_before_start(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)

    response = client.get(
        f"/api/v1/encounters/{encounter['id']}/workflow", headers=auth_header(doctor_user)
    )

    assert response.status_code == 404
    assert response.json()["error_code"] == "workflow_not_found"


def test_get_workflow_by_encounter_returns_the_started_workflow(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    started = client.post(
        "/api/v1/workflows",
        json={"encounter_id": encounter["id"]},
        headers=auth_header(doctor_user),
    )
    assert started.status_code == 201, started.text

    response = client.get(
        f"/api/v1/encounters/{encounter['id']}/workflow", headers=auth_header(doctor_user)
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["workflow_id"] == started.json()["workflow_id"]
    assert body["encounter_id"] == encounter["id"]
    assert body["status"] == "waiting_for_human_review"


def test_get_workflow_by_encounter_is_scoped_for_doctors(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    started = client.post(
        "/api/v1/workflows",
        json={"encounter_id": encounter["id"]},
        headers=auth_header(doctor_user),
    )
    assert started.status_code == 201, started.text

    other_doctor = _register_and_login(client, auth_header(admin_user), role="doctor")
    response = client.get(f"/api/v1/encounters/{encounter['id']}/workflow", headers=other_doctor)

    # Unassigned doctor: indistinguishable from "no such encounter" (404,
    # non-disclosing) — and no workflow state is read before authorization.
    assert response.status_code == 404
    assert response.json()["error_code"] == "encounter_not_found"


def test_get_workflow_by_encounter_admin_can_read(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    started = client.post(
        "/api/v1/workflows",
        json={"encounter_id": encounter["id"]},
        headers=auth_header(doctor_user),
    )
    assert started.status_code == 201, started.text

    response = client.get(
        f"/api/v1/encounters/{encounter['id']}/workflow", headers=auth_header(admin_user)
    )

    assert response.status_code == 200
    assert response.json()["workflow_id"] == started.json()["workflow_id"]


# --- approve / reject ---------------------------------------------------


def test_resume_with_approve_completes_the_workflow(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    start = client.post(
        "/api/v1/workflows",
        json={"encounter_id": encounter["id"]},
        headers=auth_header(doctor_user),
    ).json()

    response = client.post(
        f"/api/v1/workflows/{start['workflow_id']}/resume",
        json={"decision": "approve"},
        headers=auth_header(doctor_user),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "completed"
    assert body["current_stage"] == "completed"
    assert body["pending_review"] is None
    assert body["clinical_document_id"] is not None

    document = client.get(
        f"/api/v1/clinical-documents/{body['clinical_document_id']}",
        headers=auth_header(doctor_user),
    )
    assert document.status_code == 200
    assert document.json()["status"] == "drafted"
    assert document.json()["authored_by_id"] == str(doctor_user.id)


def test_resume_with_reject_terminates_the_workflow(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    start = client.post(
        "/api/v1/workflows",
        json={"encounter_id": encounter["id"]},
        headers=auth_header(doctor_user),
    ).json()

    response = client.post(
        f"/api/v1/workflows/{start['workflow_id']}/resume",
        json={"decision": "reject", "rejection_reason": "Documentation insufficient."},
        headers=auth_header(doctor_user),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "rejected"
    assert body["current_stage"] == "rejected"


def test_only_the_assigned_doctor_may_reject_a_draft(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    """AUD-015: rejecting ends the clinical review, so an admin may not do it."""

    encounter = _ready_encounter(client, admin_user, doctor_user)
    start = client.post(
        "/api/v1/workflows",
        json={"encounter_id": encounter["id"]},
        headers=auth_header(doctor_user),
    ).json()
    path = f"/api/v1/workflows/{start['workflow_id']}/resume"

    denied = client.post(
        path,
        json={"decision": "reject", "rejection_reason": "Not a clinician decision."},
        headers=auth_header(admin_user),
    )
    assert denied.status_code == 403, denied.text
    assert denied.json()["error_code"] == "workflow_reject_not_allowed"
    regenerate = client.post(
        path,
        json={"decision": "reject", "rejection_reason": "Try again.", "regenerate": True},
        headers=auth_header(admin_user),
    )
    assert regenerate.status_code == 403
    assert regenerate.json()["error_code"] == "workflow_regenerate_not_allowed"

    still_waiting = client.get(
        f"/api/v1/workflows/{start['workflow_id']}", headers=auth_header(doctor_user)
    )
    assert still_waiting.status_code == 200
    assert still_waiting.json()["status"] == "waiting_for_human_review"
    allowed = client.post(
        path,
        json={"decision": "reject", "rejection_reason": "Documentation insufficient."},
        headers=auth_header(doctor_user),
    )
    assert allowed.status_code == 200
    assert allowed.json()["status"] == "rejected"


def test_reject_without_a_reason_is_rejected(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    start = client.post(
        "/api/v1/workflows",
        json={"encounter_id": encounter["id"]},
        headers=auth_header(doctor_user),
    ).json()

    response = client.post(
        f"/api/v1/workflows/{start['workflow_id']}/resume",
        json={"decision": "reject"},
        headers=auth_header(doctor_user),
    )

    assert response.status_code == 400
    assert response.json()["error_code"] == "workflow_rejection_reason_required"


def test_resuming_an_already_completed_workflow_is_rejected(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    start = client.post(
        "/api/v1/workflows",
        json={"encounter_id": encounter["id"]},
        headers=auth_header(doctor_user),
    ).json()
    client.post(
        f"/api/v1/workflows/{start['workflow_id']}/resume",
        json={"decision": "approve"},
        headers=auth_header(doctor_user),
    )

    response = client.post(
        f"/api/v1/workflows/{start['workflow_id']}/resume",
        json={"decision": "approve"},
        headers=auth_header(doctor_user),
    )

    assert response.status_code == 409
    assert response.json()["error_code"] == "workflow_not_resumable"


def test_invalid_review_decision_is_rejected_by_schema_validation(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    start = client.post(
        "/api/v1/workflows",
        json={"encounter_id": encounter["id"]},
        headers=auth_header(doctor_user),
    ).json()

    response = client.post(
        f"/api/v1/workflows/{start['workflow_id']}/resume",
        json={"decision": "maybe_later"},
        headers=auth_header(doctor_user),
    )

    assert response.status_code == 422


# --- status / not-found ---------------------------------------------------


def test_get_workflow_status(client: TestClient, admin_user: User, doctor_user: User) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    start = client.post(
        "/api/v1/workflows",
        json={"encounter_id": encounter["id"]},
        headers=auth_header(doctor_user),
    ).json()

    response = client.get(
        f"/api/v1/workflows/{start['workflow_id']}", headers=auth_header(doctor_user)
    )

    assert response.status_code == 200
    assert response.json()["status"] == "waiting_for_human_review"


def test_get_nonexistent_workflow_returns_404(client: TestClient, doctor_user: User) -> None:
    response = client.get(f"/api/v1/workflows/{uuid.uuid4()}", headers=auth_header(doctor_user))

    assert response.status_code == 404
    assert response.json()["error_code"] == "workflow_not_found"


# --- authorization / IDOR (spec Section 25) -----------------------------


def test_admin_can_start_and_view_any_workflow_but_cannot_approve(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)

    start = client.post(
        "/api/v1/workflows",
        json={"encounter_id": encounter["id"]},
        headers=auth_header(admin_user),
    )
    assert start.status_code == 201

    fetched = client.get(
        f"/api/v1/workflows/{start.json()['workflow_id']}",
        headers=auth_header(admin_user),
    )
    assert fetched.status_code == 200
    assert fetched.json()["status"] == "waiting_for_human_review"

    resume = client.post(
        f"/api/v1/workflows/{start.json()['workflow_id']}/resume",
        json={"decision": "approve"},
        headers=auth_header(admin_user),
    )
    assert resume.status_code == 403
    assert resume.json()["error_code"] == "workflow_approve_not_allowed"
    listed = client.get(
        f"/api/v1/encounters/{encounter['id']}/clinical-documents",
        headers=auth_header(doctor_user),
    ).json()
    assert listed["total"] == 0

    approved = client.post(
        f"/api/v1/workflows/{start.json()['workflow_id']}/resume",
        json={"decision": "approve"},
        headers=auth_header(doctor_user),
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "completed"


def test_unassigned_doctor_cannot_start_workflow_idor(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    outsider_headers = _register_and_login(client, auth_header(admin_user), role="doctor")

    response = client.post(
        "/api/v1/workflows", json={"encounter_id": encounter["id"]}, headers=outsider_headers
    )

    assert response.status_code == 404
    assert response.json()["error_code"] == "encounter_not_found"


def test_unassigned_doctor_cannot_view_workflow_idor(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    start = client.post(
        "/api/v1/workflows",
        json={"encounter_id": encounter["id"]},
        headers=auth_header(doctor_user),
    ).json()
    outsider_headers = _register_and_login(client, auth_header(admin_user), role="doctor")

    response = client.get(f"/api/v1/workflows/{start['workflow_id']}", headers=outsider_headers)

    assert response.status_code == 404
    assert response.json()["error_code"] == "encounter_not_found"


def test_unassigned_doctor_cannot_resume_workflow_idor(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    """Explicit IDOR check (spec Section 25): a doctor must not be able to
    resume another doctor's workflow simply by guessing/changing a
    workflow_id."""

    encounter = _ready_encounter(client, admin_user, doctor_user)
    start = client.post(
        "/api/v1/workflows",
        json={"encounter_id": encounter["id"]},
        headers=auth_header(doctor_user),
    ).json()
    outsider_headers = _register_and_login(client, auth_header(admin_user), role="doctor")

    response = client.post(
        f"/api/v1/workflows/{start['workflow_id']}/resume",
        json={"decision": "approve"},
        headers=outsider_headers,
    )

    assert response.status_code == 404
    assert response.json()["error_code"] == "encounter_not_found"

    # And the workflow must still be untouched — genuinely still waiting.
    still_waiting = client.get(
        f"/api/v1/workflows/{start['workflow_id']}", headers=auth_header(doctor_user)
    )
    assert still_waiting.json()["status"] == "waiting_for_human_review"


def test_anonymous_caller_cannot_touch_workflows(client: TestClient) -> None:
    response = client.post("/api/v1/workflows", json={"encounter_id": str(uuid.uuid4())})

    assert response.status_code == 401


# --- audit integration (spec Section 24) -----------------------------------


def test_workflow_lifecycle_produces_expected_audit_events(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    start = client.post(
        "/api/v1/workflows",
        json={"encounter_id": encounter["id"]},
        headers=auth_header(doctor_user),
    ).json()
    client.post(
        f"/api/v1/workflows/{start['workflow_id']}/resume",
        json={"decision": "approve"},
        headers=auth_header(doctor_user),
    )

    audit_response = client.get(
        "/api/v1/audit-events",
        params={"entity_type": "workflow", "entity_id": start["workflow_id"]},
        headers=auth_header(admin_user),
    )

    assert audit_response.status_code == 200
    actions = {event["action"] for event in audit_response.json()["items"]}
    assert {
        "workflow.started",
        "workflow.human_review_decided",
        "workflow.completed",
    }.issubset(actions)
