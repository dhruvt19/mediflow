"""SEC-005: correlation follows persisted execution state, never authorization."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.models.audit_event import AuditEvent
from app.models.workflow_action_execution import WorkflowActionExecution
from app.services.audit_service import AuditService
from tests.conftest import auth_header
from tests.helpers import create_encounter, create_intake, create_patient
from tests.raw_factories import make_user


def ready_encounter(client, admin_user, doctor_user) -> str:
    patient = create_patient(client, auth_header(admin_user))
    encounter = create_encounter(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        assigned_doctor_id=str(doctor_user.id),
    )
    response = client.patch(
        f"/api/v1/encounters/{encounter['id']}/status",
        json={"status": "in_progress"},
        headers=auth_header(doctor_user),
    )
    assert response.status_code == 200, response.text
    create_intake(client, auth_header(admin_user), encounter_id=encounter["id"])
    return encounter["id"]


def start(client, admin_user, doctor_user, correlation: str | None) -> tuple[str, str]:
    encounter_id = ready_encounter(client, admin_user, doctor_user)
    headers = auth_header(doctor_user)
    if correlation is not None:
        headers["X-Correlation-ID"] = correlation
    response = client.post(
        "/api/v1/workflows", json={"encounter_id": encounter_id}, headers=headers
    )
    assert response.status_code == 201, response.text
    return response.json()["workflow_id"], response.headers["X-Correlation-ID"]


@pytest.mark.parametrize("supplied", [None, "", "opaque-existing-trace", "not-a-uuid"])
def test_request_correlation_preserves_existing_opaque_header_contract(
    client, doctor_user, supplied: str | None
) -> None:
    headers = auth_header(doctor_user)
    if supplied is not None:
        headers["X-Correlation-ID"] = supplied
    response = client.get("/api/v1/users/me", headers=headers)
    assert response.status_code == 200
    actual = response.headers["X-Correlation-ID"]
    if supplied:
        assert actual == supplied
    else:
        assert str(uuid.UUID(actual)) == actual


@pytest.mark.parametrize("supplied", [None, "", "workflow-origin"])
def test_workflow_creation_checkpoint_audit_and_cross_request_resume(
    client, admin_user, doctor_user, db_session, supplied: str | None
) -> None:
    workflow_id, correlation = start(client, admin_user, doctor_user, supplied)
    runtime = client.app.state.graph_runtime
    before = runtime.get_state(workflow_id=uuid.UUID(workflow_id))
    assert before.values["correlation_id"] == correlation
    assert before.values["workflow_id"] == workflow_id
    response = client.post(
        f"/api/v1/workflows/{workflow_id}/resume",
        json={"decision": "approve"},
        headers={**auth_header(doctor_user), "X-Correlation-ID": "different-resume-request"},
    )
    assert response.status_code == 200, response.text
    assert response.headers["X-Correlation-ID"] == "different-resume-request"
    after = runtime.get_state(workflow_id=uuid.UUID(workflow_id))
    assert after.values["correlation_id"] == correlation
    events = list(
        db_session.scalars(select(AuditEvent).where(AuditEvent.entity_id == uuid.UUID(workflow_id)))
    )
    assert {"workflow.started", "workflow.human_review_decided", "workflow.completed"} <= {
        e.action for e in events
    }
    assert all(e.event_metadata["correlation_id"] == correlation for e in events)
    assert all(e.actor_id == doctor_user.id for e in events)


def test_multiple_workflows_do_not_share_durable_context(client, admin_user, doctor_user) -> None:
    first, c1 = start(client, admin_user, doctor_user, None)
    second, c2 = start(client, admin_user, doctor_user, None)
    assert first != second and c1 != c2
    runtime = client.app.state.graph_runtime
    for workflow_id, correlation in ((first, c1), (second, c2)):
        assert (
            runtime.get_state(workflow_id=uuid.UUID(workflow_id)).values["correlation_id"]
            == correlation
        )


def test_multiple_actions_and_duplicate_replay_keep_origin_correlation(
    client, admin_user, doctor_user, db_session
) -> None:
    workflow_id, correlation = start(client, admin_user, doctor_user, "action-origin")
    approved = client.post(
        f"/api/v1/workflows/{workflow_id}/resume",
        json={"decision": "approve"},
        headers=auth_header(doctor_user),
    )
    assert approved.status_code == 200, approved.text
    payloads = [
        {
            "action_type": "create_patient_task",
            "title": "Synthetic first",
            "description": "Synthetic only",
        },
        {
            "action_type": "generate_patient_communication_draft",
            "communication_type": "patient_message",
            "subject": "Synthetic",
            "body": "Synthetic only",
        },
        {
            "action_type": "create_follow_up_appointment",
            "scheduled_start": "2035-01-01T10:00:00Z",
            "scheduled_end": "2035-01-01T10:30:00Z",
            "reason": "Synthetic only",
        },
    ]
    ids = []
    for payload in payloads:
        response = client.post(
            f"/api/v1/workflows/{workflow_id}/actions",
            json=payload,
            headers={**auth_header(doctor_user), "X-Correlation-ID": "later-action-request"},
        )
        assert response.status_code == 200, response.text
        assert response.headers["X-Correlation-ID"] == "later-action-request"
        body = response.json()
        assert body["status"] == "succeeded"
        ids.append(body["id"])
        execution = db_session.get(WorkflowActionExecution, uuid.UUID(body["id"]))
        assert execution.input_metadata["correlation_id"] == correlation
        resource_events = list(
            db_session.scalars(
                select(AuditEvent).where(AuditEvent.entity_id == uuid.UUID(body["resource_id"]))
            )
        )
        assert resource_events and all(
            e.event_metadata["correlation_id"] == correlation for e in resource_events
        )
    assert len(set(ids)) == 3
    replay = client.post(
        f"/api/v1/workflows/{workflow_id}/actions",
        json=payloads[0],
        headers={**auth_header(doctor_user), "X-Correlation-ID": "duplicate-request"},
    )
    assert replay.status_code == 200 and replay.json()["id"] == ids[0]
    events = list(
        db_session.scalars(select(AuditEvent).where(AuditEvent.entity_id == uuid.UUID(workflow_id)))
    )
    assert any(e.action == "workflow.action_duplicate_prevented" for e in events)
    assert all(e.event_metadata["correlation_id"] == correlation for e in events)


def test_correlation_id_does_not_grant_workflow_access(
    client, admin_user, doctor_user, db_session
) -> None:
    from app.models.enums import UserRole

    outsider = make_user(db_session, role=UserRole.DOCTOR)
    workflow_id, correlation = start(client, admin_user, doctor_user, "known-victim-trace")
    headers = {**auth_header(outsider), "X-Correlation-ID": correlation}
    for method, suffix, payload in [
        ("GET", "", None),
        ("POST", "/resume", {"decision": "approve"}),
        ("POST", "/actions", {"action_type": "create_patient_task", "title": "Forbidden"}),
    ]:
        response = client.request(
            method, f"/api/v1/workflows/{workflow_id}{suffix}", json=payload, headers=headers
        )
        assert response.status_code == 404, response.text
    state = client.app.state.graph_runtime.get_state(workflow_id=uuid.UUID(workflow_id))
    assert state.values["correlation_id"] == correlation and state.next == ("human_review",)


def test_audit_correlation_is_explicit_and_does_not_mutate_input(db_session, admin_user) -> None:
    metadata = {"correlation_id": "untrusted-metadata", "encounter_id": str(uuid.uuid4())}
    entity_id = uuid.uuid4()
    AuditService(db_session).record(
        actor_id=admin_user.id,
        action="workflow.started",
        entity_type="workflow",
        entity_id=entity_id,
        metadata=metadata,
        correlation_id="durable-origin",
    )
    event = db_session.scalar(select(AuditEvent).where(AuditEvent.entity_id == entity_id))
    assert event.event_metadata["correlation_id"] == "durable-origin"
    assert metadata["correlation_id"] == "untrusted-metadata"
