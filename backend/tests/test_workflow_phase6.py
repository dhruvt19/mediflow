"""Phase 6 workflow approval, rejection, authorization, and crash-window tests."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.models.enums import ClinicalDocumentStatus
from app.models.user import User
from app.orchestration.identifiers import compute_workflow_id
from app.orchestration.runtime import GraphRuntime
from app.orchestration.state import ReviewDecision
from app.services.clinical_document_service import ClinicalDocumentService
from tests.conftest import auth_header
from tests.helpers import create_encounter, create_intake, create_patient


def _ready_encounter(client: TestClient, admin_user: User, doctor_user: User) -> dict:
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
    create_intake(client, auth_header(admin_user), encounter_id=encounter["id"])
    return encounter


def _start(client: TestClient, doctor_user: User, encounter_id: str) -> dict:
    response = client.post(
        "/api/v1/workflows",
        json={"encounter_id": encounter_id},
        headers=auth_header(doctor_user),
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_get_workflow_exposes_draft_while_waiting(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    started = _start(client, doctor_user, encounter["id"])
    fetched = client.get(
        f"/api/v1/workflows/{started['workflow_id']}", headers=auth_header(doctor_user)
    )
    assert fetched.status_code == 200
    body = fetched.json()
    assert body["status"] == "waiting_for_human_review"
    assert body["clinical_document_id"] is None
    assert body["documentation_draft"]["content"]
    assert body["documentation_draft"]["document_insufficient"] is True
    assert "assessment" in {item["name"] for item in body["documentation_draft"]["sections"]}
    assert body["knowledge_evidence"] is not None


def test_approval_creates_exactly_one_drafted_document(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    started = _start(client, doctor_user, encounter["id"])
    listed_before = client.get(
        f"/api/v1/encounters/{encounter['id']}/clinical-documents",
        headers=auth_header(doctor_user),
    ).json()
    assert listed_before["total"] == 0

    approved = client.post(
        f"/api/v1/workflows/{started['workflow_id']}/resume",
        json={"decision": "approve"},
        headers=auth_header(doctor_user),
    )
    assert approved.status_code == 200, approved.text
    body = approved.json()
    assert body["clinical_document_id"] is not None
    assert body["status"] == "completed"

    listed = client.get(
        f"/api/v1/encounters/{encounter['id']}/clinical-documents",
        headers=auth_header(doctor_user),
    ).json()
    assert listed["total"] == 1
    document = listed["items"][0]
    assert document["id"] == body["clinical_document_id"]
    assert document["status"] == ClinicalDocumentStatus.DRAFTED.value
    assert document["authored_by_id"] == str(doctor_user.id)

    # Approval is not submit or finalize.
    assert document["status"] != "pending_review"
    assert document["status"] != "finalized"


def test_approval_does_not_call_finalize_or_submit(
    client: TestClient,
    admin_user: User,
    doctor_user: User,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    def _finalize(*_args: object, **_kwargs: object) -> None:
        calls.append("finalize")
        raise AssertionError("workflow approval must not call finalize()")

    def _submit(*_args: object, **_kwargs: object) -> None:
        calls.append("submit_for_review")
        raise AssertionError("workflow approval must not call submit_for_review()")

    monkeypatch.setattr(ClinicalDocumentService, "finalize", _finalize)
    monkeypatch.setattr(ClinicalDocumentService, "submit_for_review", _submit)

    encounter = _ready_encounter(client, admin_user, doctor_user)
    started = _start(client, doctor_user, encounter["id"])
    approved = client.post(
        f"/api/v1/workflows/{started['workflow_id']}/resume",
        json={"decision": "approve"},
        headers=auth_header(doctor_user),
    )
    assert approved.status_code == 200, approved.text
    assert calls == []
    assert approved.json()["clinical_document_id"] is not None


def test_documentation_agent_creates_zero_documents_on_start(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    _start(client, doctor_user, encounter["id"])
    listed = client.get(
        f"/api/v1/encounters/{encounter['id']}/clinical-documents",
        headers=auth_header(doctor_user),
    ).json()
    assert listed["total"] == 0


def test_admin_cannot_approve_and_persist(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    started = _start(client, doctor_user, encounter["id"])
    response = client.post(
        f"/api/v1/workflows/{started['workflow_id']}/resume",
        json={"decision": "approve"},
        headers=auth_header(admin_user),
    )
    assert response.status_code == 403
    assert response.json()["error_code"] == "workflow_approve_not_allowed"
    listed = client.get(
        f"/api/v1/encounters/{encounter['id']}/clinical-documents",
        headers=auth_header(doctor_user),
    ).json()
    assert listed["total"] == 0
    still = client.get(
        f"/api/v1/workflows/{started['workflow_id']}", headers=auth_header(doctor_user)
    ).json()
    assert still["status"] == "waiting_for_human_review"
    assert still["clinical_document_id"] is None


def test_unauthorized_doctor_cannot_approve_another_encounter(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    started = _start(client, doctor_user, encounter["id"])
    other = client.post(
        "/api/v1/auth/register",
        headers=auth_header(admin_user),
        json={
            "email": f"other.{uuid.uuid4().hex[:8]}@mediflow.example.com",
            "password": "AnotherStrongPass1",
            "full_name": "Dr Other",
            "role": "doctor",
        },
    )
    assert other.status_code == 201
    login = client.post(
        "/api/v1/auth/login",
        data={"username": other.json()["email"], "password": "AnotherStrongPass1"},
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    response = client.post(
        f"/api/v1/workflows/{started['workflow_id']}/resume",
        json={"decision": "approve"},
        headers=headers,
    )
    assert response.status_code == 404


def test_rejection_creates_zero_documents_and_does_not_regenerate(
    client: TestClient, admin_user: User, doctor_user: User, _shared_graph_runtime: GraphRuntime
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    started = _start(client, doctor_user, encounter["id"])
    workflow_id = uuid.UUID(started["workflow_id"])
    before = _shared_graph_runtime.get_state(workflow_id=workflow_id)
    draft_before = before.values["documentation_context"]

    response = client.post(
        f"/api/v1/workflows/{started['workflow_id']}/resume",
        json={"decision": "reject", "rejection_reason": "Not clinically adequate."},
        headers=auth_header(doctor_user),
    )
    assert response.status_code == 200
    assert response.json()["status"] == "rejected"
    assert response.json()["clinical_document_id"] is None

    listed = client.get(
        f"/api/v1/encounters/{encounter['id']}/clinical-documents",
        headers=auth_header(doctor_user),
    ).json()
    assert listed["total"] == 0

    after = _shared_graph_runtime.get_state(workflow_id=workflow_id)
    assert after.next == ()
    assert after.values["documentation_context"] == draft_before
    assert after.values.get("human_review_decision") == ReviewDecision.REJECT.value


def test_create_document_domain_failure_is_atomic(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    started = _start(client, doctor_user, encounter["id"])
    closed = client.patch(
        f"/api/v1/encounters/{encounter['id']}/status",
        json={"status": "completed"},
        headers=auth_header(doctor_user),
    )
    assert closed.status_code == 200

    response = client.post(
        f"/api/v1/workflows/{started['workflow_id']}/resume",
        json={"decision": "approve"},
        headers=auth_header(doctor_user),
    )
    assert response.status_code == 409
    assert response.json()["error_code"] == "invalid_state_transition"

    still = client.get(
        f"/api/v1/workflows/{started['workflow_id']}", headers=auth_header(doctor_user)
    ).json()
    assert still["status"] == "waiting_for_human_review"
    assert still["clinical_document_id"] is None
    listed = client.get(
        f"/api/v1/encounters/{encounter['id']}/clinical-documents",
        headers=auth_header(doctor_user),
    ).json()
    assert listed["total"] == 0
    audits = client.get(
        "/api/v1/audit-events",
        params={"entity_type": "clinical_document", "actor_id": str(doctor_user.id)},
        headers=auth_header(admin_user),
    )
    assert audits.status_code == 200
    assert audits.json()["total"] == 0
    for item in audits.json()["items"]:
        metadata = item.get("metadata") or {}
        assert metadata.get("encounter_id") != encounter["id"]
    workflow_audits = client.get(
        "/api/v1/audit-events",
        params={"entity_type": "workflow", "entity_id": started["workflow_id"]},
        headers=auth_header(admin_user),
    )
    assert workflow_audits.status_code == 200
    actions = {item["action"] for item in workflow_audits.json()["items"]}
    assert "workflow.human_review_decided" not in actions
    assert "workflow.completed" not in actions


def test_compensating_persist_after_graph_completes_without_row(
    client: TestClient,
    admin_user: User,
    doctor_user: User,
    _shared_graph_runtime: GraphRuntime,
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    started = _start(client, doctor_user, encounter["id"])
    workflow_id = uuid.UUID(started["workflow_id"])
    _shared_graph_runtime.resume("approve", workflow_id=workflow_id)
    snapshot = _shared_graph_runtime.get_state(workflow_id=workflow_id)
    assert snapshot.values.get("current_stage") == "completed"
    assert snapshot.values.get("clinical_document_id") in {None, ""}

    listed_before = client.get(
        f"/api/v1/encounters/{encounter['id']}/clinical-documents",
        headers=auth_header(doctor_user),
    ).json()
    assert listed_before["total"] == 0

    # BE-17: a read reports the gap but never writes.
    fetched = client.get(
        f"/api/v1/workflows/{started['workflow_id']}", headers=auth_header(doctor_user)
    )
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["needs_reconciliation"] is True
    assert fetched.json()["clinical_document_id"] is None
    still_none = client.get(
        f"/api/v1/encounters/{encounter['id']}/clinical-documents",
        headers=auth_header(doctor_user),
    ).json()
    assert still_none["total"] == 0

    # The explicit, idempotent repair creates the missing document once.
    reconciled = client.post(
        f"/api/v1/workflows/{started['workflow_id']}/reconcile", headers=auth_header(doctor_user)
    )
    assert reconciled.status_code == 200, reconciled.text
    body = reconciled.json()
    assert body["clinical_document_id"] is not None
    listed = client.get(
        f"/api/v1/encounters/{encounter['id']}/clinical-documents",
        headers=auth_header(doctor_user),
    ).json()
    assert listed["total"] == 1
    assert listed["items"][0]["status"] == "drafted"

    again = client.post(
        f"/api/v1/workflows/{started['workflow_id']}/reconcile", headers=auth_header(doctor_user)
    ).json()
    assert again["clinical_document_id"] == body["clinical_document_id"]
    fetched_again = client.get(
        f"/api/v1/workflows/{started['workflow_id']}", headers=auth_header(doctor_user)
    ).json()
    assert fetched_again["clinical_document_id"] == body["clinical_document_id"]
    assert fetched_again["needs_reconciliation"] is False
    listed_again = client.get(
        f"/api/v1/encounters/{encounter['id']}/clinical-documents",
        headers=auth_header(doctor_user),
    ).json()
    assert listed_again["total"] == 1


def test_restart_before_approval_preserves_draft_and_creates_no_document(
    client: TestClient, admin_user: User, doctor_user: User, _shared_graph_runtime: GraphRuntime
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    started = _start(client, doctor_user, encounter["id"])
    workflow_id = compute_workflow_id(uuid.UUID(encounter["id"]))
    snapshot = _shared_graph_runtime.get_state(workflow_id=workflow_id)
    assert snapshot.values["documentation_context"]["mock"] is False
    assert snapshot.values.get("clinical_document_id") in {None, ""}
    listed = client.get(
        f"/api/v1/encounters/{encounter['id']}/clinical-documents",
        headers=auth_header(doctor_user),
    ).json()
    assert listed["total"] == 0
    assert started["workflow_id"] == str(workflow_id)


def test_restart_after_approval_preserves_clinical_document_id(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    started = _start(client, doctor_user, encounter["id"])
    approved = client.post(
        f"/api/v1/workflows/{started['workflow_id']}/resume",
        json={"decision": "approve"},
        headers=auth_header(doctor_user),
    )
    assert approved.status_code == 200, approved.text
    document_id = approved.json()["clinical_document_id"]
    assert document_id is not None

    rebuilt = GraphRuntime.create(get_settings().database_url, min_size=1, max_size=2)
    try:
        snapshot = rebuilt.get_state(workflow_id=uuid.UUID(started["workflow_id"]))
        assert snapshot.values.get("clinical_document_id") == document_id
        assert snapshot.next == ()
    finally:
        rebuilt.close()
