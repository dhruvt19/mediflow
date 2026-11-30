"""Phase 8 workflow action engine against real PostgreSQL and the API."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.appointment import Appointment
from app.models.audit_event import AuditEvent
from app.models.clinical_document import ClinicalDocument
from app.models.enums import (
    AppointmentStatus,
    AuditAction,
    PatientTaskStatus,
    WorkflowActionStatus,
    WorkflowActionType,
)
from app.models.patient_task import PatientTask
from app.models.user import User
from app.models.workflow_action_execution import WorkflowActionExecution
from app.orchestration.runtime import GraphRuntime
from app.workflow_actions.identity import logical_action_idempotency_key
from tests.conftest import auth_header
from tests.helpers import create_appointment, create_encounter, create_intake, create_patient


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


def _approve(client: TestClient, admin_user: User, doctor_user: User) -> tuple[dict, dict]:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    started = client.post(
        "/api/v1/workflows",
        json={"encounter_id": encounter["id"]},
        headers=auth_header(doctor_user),
    )
    assert started.status_code == 201, started.text
    approved = client.post(
        f"/api/v1/workflows/{started.json()['workflow_id']}/resume",
        json={"decision": "approve"},
        headers=auth_header(doctor_user),
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "completed"
    assert approved.json()["clinical_document_id"] is not None
    return encounter, approved.json()


def _task_payload(title: str = "Call patient") -> dict:
    return {
        "action_type": "create_patient_task",
        "title": title,
        "description": "Confirm the symptom duration.",
    }


def _post_action(
    client: TestClient, doctor_user: User, workflow_id: str, payload: dict, **headers: str
) -> TestClient:
    merged = auth_header(doctor_user)
    merged.update(headers)
    return client.post(f"/api/v1/workflows/{workflow_id}/actions", json=payload, headers=merged)


def test_action_requires_approval_and_does_not_replace_the_graph_mock(
    client: TestClient,
    admin_user: User,
    doctor_user: User,
    _shared_graph_runtime: GraphRuntime,
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    started = client.post(
        "/api/v1/workflows",
        json={"encounter_id": encounter["id"]},
        headers=auth_header(doctor_user),
    )
    assert started.status_code == 201, started.text
    workflow_id = started.json()["workflow_id"]
    early = _post_action(client, doctor_user, workflow_id, _task_payload())
    assert early.status_code == 409
    assert early.json()["error_code"] == "workflow_action_approval_required"

    approved = client.post(
        f"/api/v1/workflows/{workflow_id}/resume",
        json={"decision": "approve"},
        headers=auth_header(doctor_user),
    )
    assert approved.status_code == 200, approved.text
    snapshot = _shared_graph_runtime.get_state(workflow_id=uuid.UUID(workflow_id))
    # AUD-037: the production node completes the workflow and runs nothing.
    assert snapshot.values["workflow_action_result"]["mock"] is False
    assert snapshot.values["workflow_action_result"]["action_taken"] == "none"

    rejected_encounter = _ready_encounter(client, admin_user, doctor_user)
    rejected_start = client.post(
        "/api/v1/workflows",
        json={"encounter_id": rejected_encounter["id"]},
        headers=auth_header(doctor_user),
    )
    rejected = client.post(
        f"/api/v1/workflows/{rejected_start.json()['workflow_id']}/resume",
        json={"decision": "reject", "rejection_reason": "Not ready to approve."},
        headers=auth_header(doctor_user),
    )
    assert rejected.status_code == 200, rejected.text
    blocked = _post_action(
        client, doctor_user, rejected_start.json()["workflow_id"], _task_payload()
    )
    assert blocked.status_code == 409
    assert blocked.json()["error_code"] == "workflow_action_approval_required"


def test_unknown_action_and_invalid_schedule_fail_closed(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    _encounter, approved = _approve(client, admin_user, doctor_user)
    unknown = client.post(
        f"/api/v1/workflows/{approved['workflow_id']}/actions",
        json={"action_type": "prescribe_medication", "drug": "amoxicillin"},
        headers=auth_header(doctor_user),
    )
    assert unknown.status_code == 422
    assert unknown.json()["error_code"] == "validation_error"

    start = datetime.now(UTC) + timedelta(days=2)
    invalid = _post_action(
        client,
        doctor_user,
        approved["workflow_id"],
        {
            "action_type": "create_follow_up_appointment",
            "scheduled_start": (start + timedelta(hours=1)).isoformat(),
            "scheduled_end": start.isoformat(),
            "reason": "Too early",
        },
    )
    assert invalid.status_code == 400
    assert invalid.json()["error_code"] == "invalid_scheduling_data"


def test_patient_task_is_idempotent_and_audited_without_storing_the_title(
    client: TestClient, admin_user: User, doctor_user: User, db_session: Session
) -> None:
    encounter, approved = _approve(client, admin_user, doctor_user)
    workflow_id = approved["workflow_id"]
    first = _post_action(
        client, doctor_user, workflow_id, _task_payload(), **{"Idempotency-Key": "task-once"}
    )
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["status"] == "succeeded"
    assert body["resource_type"] == "patient_task"
    replay = _post_action(
        client, doctor_user, workflow_id, _task_payload(), **{"Idempotency-Key": "task-once"}
    )
    assert replay.status_code == 200, replay.text
    assert replay.json()["id"] == body["id"]
    assert replay.json()["resource_id"] == body["resource_id"]

    again = _post_action(client, doctor_user, workflow_id, _task_payload())
    assert again.status_code == 200, again.text
    assert again.json()["resource_id"] == body["resource_id"]

    other = _post_action(client, doctor_user, workflow_id, _task_payload("Schedule labs"))
    assert other.status_code == 200, other.text
    assert other.json()["resource_id"] != body["resource_id"]

    task_count = db_session.execute(
        select(func.count())
        .select_from(PatientTask)
        .where(PatientTask.workflow_id == uuid.UUID(workflow_id))
    ).scalar_one()
    assert task_count == 2
    documents = db_session.execute(
        select(func.count())
        .select_from(ClinicalDocument)
        .where(ClinicalDocument.encounter_id == uuid.UUID(encounter["id"]))
    ).scalar_one()
    assert documents == 1

    execution = db_session.get(WorkflowActionExecution, uuid.UUID(body["id"]))
    assert execution is not None
    assert "title" not in execution.input_metadata
    assert "description" not in execution.input_metadata
    audits = list(
        db_session.execute(
            select(AuditEvent).where(AuditEvent.entity_id == uuid.UUID(workflow_id))
        ).scalars()
    )
    actions = {row.action for row in audits}
    assert "workflow.action_succeeded" in actions
    assert "workflow.action_duplicate_prevented" in actions
    for row in audits:
        if row.action.startswith("workflow.action_"):
            assert "title" not in (row.event_metadata or {})
            assert "description" not in (row.event_metadata or {})

    listed = client.get(
        f"/api/v1/workflows/{workflow_id}/actions",
        headers=auth_header(doctor_user),
    )
    assert listed.status_code == 200, listed.text
    assert listed.json()["total"] == 2


def test_communication_draft_is_stored_and_not_sent(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    _encounter, approved = _approve(client, admin_user, doctor_user)
    created = _post_action(
        client,
        doctor_user,
        approved["workflow_id"],
        {
            "action_type": "generate_patient_communication_draft",
            "communication_type": "care_instruction",
            "subject": "After your visit",
            "body": "Rest and call if the pain increases.",
        },
    )
    assert created.status_code == 200, created.text
    assert created.json()["status"] == "succeeded"
    draft = client.get(
        f"/api/v1/communication-drafts/{created.json()['resource_id']}",
        headers=auth_header(doctor_user),
    )
    assert draft.status_code == 200, draft.text
    assert draft.json()["status"] == "draft"
    assert draft.json()["body"] == "Rest and call if the pain increases."


def test_follow_up_uses_the_encounter_doctor_and_reports_overlap_as_failed(
    client: TestClient, admin_user: User, doctor_user: User, db_session: Session
) -> None:
    encounter, approved = _approve(client, admin_user, doctor_user)
    workflow_id = uuid.UUID(approved["workflow_id"])
    correlation_id = client.app.state.graph_runtime.get_state(workflow_id=workflow_id).values[
        "correlation_id"
    ]
    start = datetime.now(UTC) + timedelta(days=4)
    end = start + timedelta(minutes=30)
    create_appointment(
        client,
        auth_header(admin_user),
        patient_id=encounter["patient_id"],
        doctor_id=str(doctor_user.id),
        scheduled_start=start.isoformat(),
        scheduled_end=end.isoformat(),
        reason="Already booked",
    )
    payload = {
        "action_type": "create_follow_up_appointment",
        "scheduled_start": start.isoformat(),
        "scheduled_end": end.isoformat(),
        "reason": "Wound check",
    }
    failed = _post_action(client, doctor_user, approved["workflow_id"], payload)
    assert failed.status_code == 200, failed.text
    assert failed.json()["status"] == "failed"
    assert failed.json()["error_code"] == "appointment_overlap"
    assert failed.json()["resource_id"] is None
    # AUD-029: the conflict proposes free slots of the same length for this doctor.
    alternatives = failed.json()["alternative_slots"]
    assert 1 <= len(alternatives) <= 3
    for slot in alternatives:
        slot_start = datetime.fromisoformat(slot["scheduled_start"])
        slot_end = datetime.fromisoformat(slot["scheduled_end"])
        assert slot_end - slot_start == end - start
        assert slot_start >= end or slot_end <= start  # never the booked slot
    assert "Next free times" in failed.json()["error_message"]
    failed_execution = db_session.get(WorkflowActionExecution, uuid.UUID(failed.json()["id"]))
    assert failed_execution.input_metadata["correlation_id"] == correlation_id

    scheduled = db_session.execute(
        select(func.count())
        .select_from(Appointment)
        .where(
            Appointment.doctor_id == doctor_user.id,
            Appointment.status == AppointmentStatus.SCHEDULED,
        )
    ).scalar_one()
    assert scheduled == 1

    blocking = client.get("/api/v1/appointments", headers=auth_header(admin_user)).json()["items"]
    blocker_id = next(item["id"] for item in blocking if item["reason"] == "Already booked")
    cancelled = client.patch(
        f"/api/v1/appointments/{blocker_id}/status",
        json={"status": "cancelled"},
        headers=auth_header(admin_user),
    )
    assert cancelled.status_code == 200, cancelled.text

    recovered = _post_action(client, doctor_user, approved["workflow_id"], payload)
    assert recovered.status_code == 200, recovered.text
    assert recovered.json()["status"] == "succeeded"
    assert recovered.json()["id"] == failed.json()["id"]
    db_session.refresh(failed_execution)
    assert failed_execution.input_metadata["correlation_id"] == correlation_id
    events = list(db_session.scalars(select(AuditEvent).where(AuditEvent.entity_id == workflow_id)))
    assert any(e.action == "workflow.action_failed" for e in events)
    assert all(e.event_metadata["correlation_id"] == correlation_id for e in events)
    appointment = client.get(
        f"/api/v1/appointments/{recovered.json()['resource_id']}",
        headers=auth_header(doctor_user),
    )
    assert appointment.status_code == 200, appointment.text
    assert appointment.json()["doctor_id"] == str(doctor_user.id)
    assert appointment.json()["patient_id"] == encounter["patient_id"]
    assert appointment.json()["encounter_id"] == encounter["id"]
    assert appointment.json()["reason"] == "Wound check"


def test_running_execution_is_reclaimed_without_a_second_side_effect(
    client: TestClient, admin_user: User, doctor_user: User, db_session: Session
) -> None:
    encounter, approved = _approve(client, admin_user, doctor_user)
    workflow_id = uuid.UUID(approved["workflow_id"])
    payload = _task_payload("Recover this task")
    idempotency_key = logical_action_idempotency_key(
        action_type=WorkflowActionType.CREATE_PATIENT_TASK.value,
        parameters={
            "description": payload["description"],
            "due_at": None,
            "title": payload["title"],
        },
    )
    execution = WorkflowActionExecution(
        workflow_id=workflow_id,
        encounter_id=uuid.UUID(encounter["id"]),
        patient_id=uuid.UUID(encounter["patient_id"]),
        action_type=WorkflowActionType.CREATE_PATIENT_TASK,
        status=WorkflowActionStatus.RUNNING,
        idempotency_key=idempotency_key,
        input_metadata={},
        result_metadata={},
        created_by_id=doctor_user.id,
        started_at=datetime.now(UTC),
    )
    db_session.add(execution)
    db_session.commit()

    recovered = _post_action(client, doctor_user, approved["workflow_id"], payload)
    assert recovered.status_code == 200, recovered.text
    assert recovered.json()["status"] == "succeeded"
    assert recovered.json()["id"] == str(execution.id)

    second = _post_action(client, doctor_user, approved["workflow_id"], payload)
    assert second.json()["resource_id"] == recovered.json()["resource_id"]
    count = db_session.execute(
        select(func.count())
        .select_from(PatientTask)
        .where(PatientTask.action_execution_id == execution.id)
    ).scalar_one()
    assert count == 1


def test_different_http_idempotency_keys_share_one_domain_execution(
    client: TestClient, admin_user: User, doctor_user: User, db_session: Session
) -> None:
    _encounter, approved = _approve(client, admin_user, doctor_user)
    payload = _task_payload("Same logical task")
    first = _post_action(
        client,
        doctor_user,
        approved["workflow_id"],
        payload,
        **{"Idempotency-Key": "http-key-a"},
    )
    second = _post_action(
        client,
        doctor_user,
        approved["workflow_id"],
        payload,
        **{"Idempotency-Key": "http-key-b"},
    )
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert first.json()["status"] == "succeeded"
    assert second.json()["id"] == first.json()["id"]
    assert second.json()["resource_id"] == first.json()["resource_id"]

    workflow_id = uuid.UUID(approved["workflow_id"])
    executions = db_session.execute(
        select(func.count())
        .select_from(WorkflowActionExecution)
        .where(WorkflowActionExecution.workflow_id == workflow_id)
    ).scalar_one()
    tasks = db_session.execute(
        select(func.count()).select_from(PatientTask).where(PatientTask.workflow_id == workflow_id)
    ).scalar_one()
    duplicates = db_session.execute(
        select(func.count())
        .select_from(AuditEvent)
        .where(
            AuditEvent.action == AuditAction.WORKFLOW_ACTION_DUPLICATE_PREVENTED.value,
            AuditEvent.entity_id == workflow_id,
        )
    ).scalar_one()
    assert executions == 1
    assert tasks == 1
    assert duplicates == 1


def test_regenerate_then_approve_then_action_uses_the_current_revision(
    client: TestClient, admin_user: User, doctor_user: User, db_session: Session
) -> None:
    encounter = _ready_encounter(client, admin_user, doctor_user)
    started = client.post(
        "/api/v1/workflows",
        json={"encounter_id": encounter["id"]},
        headers=auth_header(doctor_user),
    )
    assert started.status_code == 201, started.text
    workflow_id = started.json()["workflow_id"]
    first_revision_id = started.json()["current_revision_id"]

    regenerated = client.post(
        f"/api/v1/workflows/{workflow_id}/resume",
        json={
            "decision": "reject",
            "rejection_reason": "Include the documented symptom duration.",
            "regenerate": True,
        },
        headers=auth_header(doctor_user),
    )
    assert regenerated.status_code == 200, regenerated.text
    assert regenerated.json()["status"] == "waiting_for_human_review"
    assert regenerated.json()["current_revision_id"] != first_revision_id
    assert regenerated.json()["clinical_document_id"] is None

    blocked = _post_action(client, doctor_user, workflow_id, _task_payload("After regenerate"))
    assert blocked.status_code == 409
    assert blocked.json()["error_code"] == "workflow_action_approval_required"

    approved = client.post(
        f"/api/v1/workflows/{workflow_id}/resume",
        json={"decision": "approve", "expected_regeneration_attempt": 1},
        headers=auth_header(doctor_user),
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "completed"
    document_id = approved.json()["clinical_document_id"]
    assert document_id is not None

    revisions = client.get(
        f"/api/v1/workflows/{workflow_id}/revisions",
        headers=auth_header(doctor_user),
    )
    assert revisions.status_code == 200, revisions.text
    by_version = {item["version_number"]: item for item in revisions.json()["items"]}
    assert by_version[1]["id"] == first_revision_id
    assert by_version[1]["clinical_document_id"] is None
    assert by_version[2]["clinical_document_id"] == document_id
    documents = client.get(
        f"/api/v1/encounters/{encounter['id']}/clinical-documents",
        headers=auth_header(doctor_user),
    ).json()
    assert documents["total"] == 1
    assert documents["items"][0]["id"] == document_id
    assert documents["items"][0]["content"] == by_version[2]["content"]

    created = _post_action(client, doctor_user, workflow_id, _task_payload("After regenerate"))
    assert created.status_code == 200, created.text
    assert created.json()["status"] == "succeeded"
    assert created.json()["workflow_id"] == workflow_id
    assert created.json()["encounter_id"] == encounter["id"]
    repeated = _post_action(client, doctor_user, workflow_id, _task_payload("After regenerate"))
    assert repeated.json()["id"] == created.json()["id"]
    assert repeated.json()["resource_id"] == created.json()["resource_id"]

    workflow_uuid = uuid.UUID(workflow_id)
    assert (
        db_session.execute(
            select(func.count())
            .select_from(WorkflowActionExecution)
            .where(WorkflowActionExecution.workflow_id == workflow_uuid)
        ).scalar_one()
        == 1
    )
    assert (
        db_session.execute(
            select(func.count())
            .select_from(PatientTask)
            .where(PatientTask.workflow_id == workflow_uuid)
        ).scalar_one()
        == 1
    )
    assert (
        db_session.execute(
            select(func.count())
            .select_from(ClinicalDocument)
            .where(ClinicalDocument.encounter_id == uuid.UUID(encounter["id"]))
        ).scalar_one()
        == 1
    )


def test_failed_execution_with_a_side_effect_cannot_run_again(
    client: TestClient, admin_user: User, doctor_user: User, db_session: Session
) -> None:
    encounter, approved = _approve(client, admin_user, doctor_user)
    workflow_id = uuid.UUID(approved["workflow_id"])
    payload = _task_payload("Do not duplicate")
    idempotency_key = logical_action_idempotency_key(
        action_type=WorkflowActionType.CREATE_PATIENT_TASK.value,
        parameters={
            "description": payload["description"],
            "due_at": None,
            "title": payload["title"],
        },
    )
    execution = WorkflowActionExecution(
        workflow_id=workflow_id,
        encounter_id=uuid.UUID(encounter["id"]),
        patient_id=uuid.UUID(encounter["patient_id"]),
        action_type=WorkflowActionType.CREATE_PATIENT_TASK,
        status=WorkflowActionStatus.FAILED,
        idempotency_key=idempotency_key,
        input_metadata={},
        result_metadata={},
        created_by_id=doctor_user.id,
    )
    db_session.add(execution)
    db_session.flush()
    db_session.add(
        PatientTask(
            patient_id=execution.patient_id,
            encounter_id=execution.encounter_id,
            workflow_id=workflow_id,
            action_execution_id=execution.id,
            title=payload["title"],
            description=payload["description"],
            status=PatientTaskStatus.OPEN,
            created_by_id=doctor_user.id,
        )
    )
    db_session.commit()

    rejected = _post_action(client, doctor_user, approved["workflow_id"], payload)
    assert rejected.status_code == 500, rejected.text
    assert rejected.json()["error_code"] == "workflow_action_execution_failed"
    db_session.expire_all()
    stored = db_session.get(WorkflowActionExecution, execution.id)
    assert stored is not None
    assert stored.status is WorkflowActionStatus.FAILED
    count = db_session.execute(
        select(func.count())
        .select_from(PatientTask)
        .where(PatientTask.action_execution_id == execution.id)
    ).scalar_one()
    assert count == 1
