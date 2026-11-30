"""Phase 7 human review, bounded regeneration, and document versioning."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.exceptions import LlmProviderError, LlmSchemaError
from app.models.user import User
from app.orchestration.identifiers import compute_workflow_id
from app.orchestration.runtime import GraphRuntime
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


def _list_documents(client: TestClient, doctor_user: User, encounter_id: str) -> dict:
    return client.get(
        f"/api/v1/encounters/{encounter_id}/clinical-documents",
        headers=auth_header(doctor_user),
    ).json()


def _list_revisions(client: TestClient, user: User, workflow_id: str) -> dict:
    response = client.get(
        f"/api/v1/workflows/{workflow_id}/revisions",
        headers=auth_header(user),
    )
    assert response.status_code == 200, response.text
    return response.json()


def _regenerate(
    client: TestClient,
    doctor_user: User,
    workflow_id: str,
    *,
    feedback: str = "Please include the documented symptom duration.",
    idempotency_key: str | None = None,
    attempt: int = 0,
) -> TestClient:
    headers = auth_header(doctor_user)
    if idempotency_key:
        headers = {**headers, "Idempotency-Key": idempotency_key}
    return client.post(
        f"/api/v1/workflows/{workflow_id}/resume",
        json={
            "decision": "reject",
            "rejection_reason": feedback,
            "regenerate": True,
            "expected_regeneration_attempt": attempt,
        },
        headers=headers,
    )


def test_initial_generation_creates_revision_but_no_clinical_document(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    started = _start(client, doctor_user, encounter["id"])
    assert started["status"] == "waiting_for_human_review"
    assert started["clinical_document_id"] is None
    assert started["regeneration_attempt"] == 0
    assert started["max_regeneration_attempts"] == 2
    assert started["current_revision_id"] is not None
    assert _list_documents(client, doctor_user, encounter["id"])["total"] == 0
    revisions = _list_revisions(client, doctor_user, started["workflow_id"])
    assert revisions["total"] == 1
    assert revisions["items"][0]["version_number"] == 1
    assert revisions["items"][0]["generation_attempt"] == 0
    assert revisions["items"][0]["clinical_document_id"] is None


def test_approve_still_persists_one_drafted_document(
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
    body = approved.json()
    assert body["status"] == "completed"
    assert body["clinical_document_id"] is not None
    listed = _list_documents(client, doctor_user, encounter["id"])
    assert listed["total"] == 1
    assert listed["items"][0]["status"] == "drafted"
    revisions = _list_revisions(client, doctor_user, started["workflow_id"])
    assert revisions["total"] == 1
    assert revisions["items"][0]["clinical_document_id"] == body["clinical_document_id"]


def test_reject_without_feedback_keeps_phase6_status(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    started = _start(client, doctor_user, encounter["id"])
    missing = client.post(
        f"/api/v1/workflows/{started['workflow_id']}/resume",
        json={"decision": "reject", "regenerate": True},
        headers=auth_header(doctor_user),
    )
    assert missing.status_code == 400
    assert missing.json()["error_code"] == "workflow_rejection_reason_required"
    whitespace = client.post(
        f"/api/v1/workflows/{started['workflow_id']}/resume",
        json={"decision": "reject", "rejection_reason": "   ", "regenerate": True},
        headers=auth_header(doctor_user),
    )
    assert whitespace.status_code == 400
    empty = client.post(
        f"/api/v1/workflows/{started['workflow_id']}/resume",
        json={"decision": "reject", "rejection_reason": "", "regenerate": True},
        headers=auth_header(doctor_user),
    )
    assert empty.status_code == 422


def test_reject_to_terminate_creates_no_document_and_no_extra_revision(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    started = _start(client, doctor_user, encounter["id"])
    rejected = client.post(
        f"/api/v1/workflows/{started['workflow_id']}/resume",
        json={"decision": "reject", "rejection_reason": "Not adequate."},
        headers=auth_header(doctor_user),
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"
    assert rejected.json()["clinical_document_id"] is None
    assert _list_documents(client, doctor_user, encounter["id"])["total"] == 0
    assert _list_revisions(client, doctor_user, started["workflow_id"])["total"] == 1


def test_reject_to_regenerate_creates_new_revision_and_no_document(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    started = _start(client, doctor_user, encounter["id"])
    first_revision = started["current_revision_id"]
    response = _regenerate(client, doctor_user, started["workflow_id"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "waiting_for_human_review"
    assert body["regeneration_attempt"] == 1
    assert body["clinical_document_id"] is None
    assert body["current_revision_id"] != first_revision
    assert _list_documents(client, doctor_user, encounter["id"])["total"] == 0
    revisions = _list_revisions(client, doctor_user, started["workflow_id"])
    assert revisions["total"] == 2
    assert [item["version_number"] for item in revisions["items"]] == [1, 2]
    assert revisions["items"][0]["content"]
    assert revisions["items"][1]["source_revision_id"] == first_revision
    assert revisions["items"][1]["reviewer_feedback"]
    assert revisions["items"][1]["reviewer_id"] == str(doctor_user.id)


def test_two_regenerations_then_limit_then_approve(
    client: TestClient, admin_user: User, doctor_user: User, _shared_graph_runtime: GraphRuntime
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    started = _start(client, doctor_user, encounter["id"])
    first = _regenerate(client, doctor_user, started["workflow_id"], feedback="First pass.")
    assert first.status_code == 200
    assert first.json()["regeneration_attempt"] == 1
    second = _regenerate(
        client, doctor_user, started["workflow_id"], feedback="Second pass.", attempt=1
    )
    assert second.status_code == 200
    assert second.json()["regeneration_attempt"] == 2
    assert second.json()["regeneration_limit_reached"] is True
    assert _list_revisions(client, doctor_user, started["workflow_id"])["total"] == 3
    assert _list_documents(client, doctor_user, encounter["id"])["total"] == 0

    blocked = _regenerate(
        client, doctor_user, started["workflow_id"], feedback="Third pass.", attempt=2
    )
    assert blocked.status_code == 409
    assert blocked.json()["error_code"] == "workflow_regeneration_limit_reached"
    still = client.get(
        f"/api/v1/workflows/{started['workflow_id']}", headers=auth_header(doctor_user)
    ).json()
    assert still["status"] == "waiting_for_human_review"
    assert still["regeneration_attempt"] == 2
    assert _list_revisions(client, doctor_user, started["workflow_id"])["total"] == 3
    snapshot = _shared_graph_runtime.get_state(workflow_id=uuid.UUID(started["workflow_id"]))
    assert snapshot.interrupts

    approved = client.post(
        f"/api/v1/workflows/{started['workflow_id']}/resume",
        json={"decision": "approve", "expected_regeneration_attempt": 2},
        headers=auth_header(doctor_user),
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "completed"
    assert approved.json()["clinical_document_id"] is not None
    listed = _list_documents(client, doctor_user, encounter["id"])
    assert listed["total"] == 1
    assert listed["items"][0]["status"] == "drafted"


def test_reject_to_terminate_remains_available_at_limit(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    started = _start(client, doctor_user, encounter["id"])
    _regenerate(client, doctor_user, started["workflow_id"], feedback="First.")
    _regenerate(client, doctor_user, started["workflow_id"], feedback="Second.", attempt=1)
    terminated = client.post(
        f"/api/v1/workflows/{started['workflow_id']}/resume",
        json={
            "decision": "reject",
            "rejection_reason": "Stop here.",
            "regenerate": False,
            "expected_regeneration_attempt": 2,
        },
        headers=auth_header(doctor_user),
    )
    assert terminated.status_code == 200
    assert terminated.json()["status"] == "rejected"
    assert terminated.json()["clinical_document_id"] is None
    assert _list_documents(client, doctor_user, encounter["id"])["total"] == 0
    assert _list_revisions(client, doctor_user, started["workflow_id"])["total"] == 3


def test_admin_cannot_regenerate_or_approve(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    started = _start(client, doctor_user, encounter["id"])
    regenerated = _regenerate(client, admin_user, started["workflow_id"])
    assert regenerated.status_code == 403
    assert regenerated.json()["error_code"] == "workflow_regenerate_not_allowed"
    approved = client.post(
        f"/api/v1/workflows/{started['workflow_id']}/resume",
        json={"decision": "approve"},
        headers=auth_header(admin_user),
    )
    assert approved.status_code == 403
    still = client.get(
        f"/api/v1/workflows/{started['workflow_id']}", headers=auth_header(doctor_user)
    ).json()
    assert still["status"] == "waiting_for_human_review"
    assert still["regeneration_attempt"] == 0
    assert _list_revisions(client, doctor_user, started["workflow_id"])["total"] == 1


def test_unassigned_doctor_cannot_regenerate_or_read_revisions(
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
    regen = client.post(
        f"/api/v1/workflows/{started['workflow_id']}/resume",
        json={
            "decision": "reject",
            "rejection_reason": "Please revise.",
            "regenerate": True,
        },
        headers=headers,
    )
    assert regen.status_code == 404
    listed = client.get(
        f"/api/v1/workflows/{started['workflow_id']}/revisions",
        headers=headers,
    )
    assert listed.status_code == 404


def test_regeneration_idempotency_key_creates_one_revision(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    started = _start(client, doctor_user, encounter["id"])
    key = f"regen-{uuid.uuid4()}"
    first = _regenerate(client, doctor_user, started["workflow_id"], idempotency_key=key)
    second = _regenerate(client, doctor_user, started["workflow_id"], idempotency_key=key)
    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json() == second.json()
    assert _list_revisions(client, doctor_user, started["workflow_id"])["total"] == 2


def test_llm_failure_leaves_previous_revision_and_interrupt(
    client: TestClient,
    admin_user: User,
    doctor_user: User,
    _shared_graph_runtime: GraphRuntime,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    started = _start(client, doctor_user, encounter["id"])
    workflow_id = uuid.UUID(started["workflow_id"])
    before = _shared_graph_runtime.get_state(workflow_id=workflow_id)
    draft_before = before.values["documentation_context"]

    def _boom(_state: object) -> None:
        raise LlmProviderError()

    monkeypatch.setattr(_shared_graph_runtime._documentation_service, "generate", _boom)
    response = _regenerate(client, doctor_user, started["workflow_id"])
    assert response.status_code == 502
    after = _shared_graph_runtime.get_state(workflow_id=workflow_id)
    assert after.interrupts
    assert after.values["documentation_context"] == draft_before
    assert int(after.values.get("regeneration_attempt") or 0) == 0
    still = client.get(
        f"/api/v1/workflows/{started['workflow_id']}", headers=auth_header(doctor_user)
    ).json()
    assert still["status"] == "waiting_for_human_review"
    assert still["regeneration_attempt"] == 0
    assert _list_revisions(client, doctor_user, started["workflow_id"])["total"] == 1
    assert _list_documents(client, doctor_user, encounter["id"])["total"] == 0


def test_malformed_revision_output_does_not_corrupt_workflow(
    client: TestClient,
    admin_user: User,
    doctor_user: User,
    _shared_graph_runtime: GraphRuntime,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    started = _start(client, doctor_user, encounter["id"])
    workflow_id = uuid.UUID(started["workflow_id"])

    def _invalid(_state: object) -> None:
        raise LlmSchemaError()

    monkeypatch.setattr(_shared_graph_runtime._documentation_service, "generate", _invalid)
    response = _regenerate(client, doctor_user, started["workflow_id"])
    assert response.status_code == 502
    snapshot = _shared_graph_runtime.get_state(workflow_id=workflow_id)
    assert snapshot.interrupts
    assert _list_revisions(client, doctor_user, started["workflow_id"])["total"] == 1


def test_restart_after_regeneration_preserves_interrupt_and_revision(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    started = _start(client, doctor_user, encounter["id"])
    regenerated = _regenerate(client, doctor_user, started["workflow_id"])
    assert regenerated.status_code == 200
    revision_id = regenerated.json()["current_revision_id"]
    rebuilt = GraphRuntime.create(get_settings().database_url, min_size=1, max_size=2)
    try:
        snapshot = rebuilt.get_state(workflow_id=uuid.UUID(started["workflow_id"]))
        assert snapshot.interrupts
    finally:
        rebuilt.close()
    fetched = client.get(
        f"/api/v1/workflows/{started['workflow_id']}", headers=auth_header(doctor_user)
    ).json()
    assert fetched["status"] == "waiting_for_human_review"
    assert fetched["regeneration_attempt"] == 1
    assert fetched["current_revision_id"] == revision_id


def test_review_events_are_audited(client: TestClient, admin_user: User, doctor_user: User) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    started = _start(client, doctor_user, encounter["id"])
    _regenerate(client, doctor_user, started["workflow_id"], feedback="Need duration.")
    audits = client.get(
        "/api/v1/audit-events",
        params={"entity_type": "workflow", "entity_id": started["workflow_id"]},
        headers=auth_header(admin_user),
    )
    assert audits.status_code == 200
    actions = {item["action"] for item in audits.json()["items"]}
    assert "workflow.started" in actions
    assert "workflow.draft_generated" in actions
    assert "workflow.regeneration_requested" in actions
    assert "workflow.regeneration_completed" in actions


def test_no_clinical_document_during_regeneration_loop(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    started = _start(client, doctor_user, encounter["id"])
    assert _list_documents(client, doctor_user, encounter["id"])["total"] == 0
    _regenerate(client, doctor_user, started["workflow_id"], feedback="One.")
    assert _list_documents(client, doctor_user, encounter["id"])["total"] == 0
    _regenerate(client, doctor_user, started["workflow_id"], feedback="Two.", attempt=1)
    assert _list_documents(client, doctor_user, encounter["id"])["total"] == 0
    assert compute_workflow_id(uuid.UUID(encounter["id"])) == uuid.UUID(started["workflow_id"])
