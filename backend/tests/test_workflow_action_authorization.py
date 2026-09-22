"""IDOR coverage for workflow actions, patient tasks, and communication drafts."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.enums import UserRole
from app.models.user import User
from app.security.password import hash_password
from tests.conftest import TEST_PASSWORD, auth_header
from tests.test_workflow_action_integration import _approve, _post_action, _task_payload


def _other_doctor(db_session: Session) -> User:
    doctor = User(
        email=f"other.{uuid.uuid4().hex[:8]}@mediflow.example.com",
        password_hash=hash_password(TEST_PASSWORD),
        full_name="Dr. Other",
        role=UserRole.DOCTOR,
        is_active=True,
    )
    db_session.add(doctor)
    db_session.commit()
    db_session.refresh(doctor)
    return doctor


def test_unassigned_doctor_cannot_execute_or_list_actions(
    client: TestClient, admin_user: User, doctor_user: User, db_session: Session
) -> None:
    _encounter, approved = _approve(client, admin_user, doctor_user)
    other = _other_doctor(db_session)
    workflow_id = approved["workflow_id"]

    execute = client.post(
        f"/api/v1/workflows/{workflow_id}/actions",
        json=_task_payload(),
        headers=auth_header(other),
    )
    assert execute.status_code == 404
    assert execute.json()["error_code"] == "encounter_not_found"

    listed = client.get(f"/api/v1/workflows/{workflow_id}/actions", headers=auth_header(other))
    assert listed.status_code == 404
    assert listed.json()["error_code"] == "encounter_not_found"

    missing = client.get(
        f"/api/v1/workflows/{uuid.uuid4()}/actions",
        headers=auth_header(doctor_user),
    )
    assert missing.status_code == 404
    assert missing.json()["error_code"] == "workflow_not_found"

    anonymous = client.post(
        f"/api/v1/workflows/{workflow_id}/actions",
        json=_task_payload(),
    )
    assert anonymous.status_code == 401


def test_admin_can_inspect_but_cannot_execute(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    _encounter, approved = _approve(client, admin_user, doctor_user)
    created = _post_action(client, doctor_user, approved["workflow_id"], _task_payload())
    assert created.status_code == 200, created.text

    forbidden = client.post(
        f"/api/v1/workflows/{approved['workflow_id']}/actions",
        json=_task_payload("Admin must not create this"),
        headers=auth_header(admin_user),
    )
    assert forbidden.status_code == 403
    assert forbidden.json()["error_code"] == "workflow_action_not_allowed"

    visible = client.get(
        f"/api/v1/patient-tasks/{created.json()['resource_id']}",
        headers=auth_header(admin_user),
    )
    assert visible.status_code == 200, visible.text
    assert visible.json()["title"] == "Call patient"

    actions = client.get(
        f"/api/v1/workflows/{approved['workflow_id']}/actions",
        headers=auth_header(admin_user),
    )
    assert actions.status_code == 200, actions.text
    assert actions.json()["total"] == 1


def test_unassigned_doctor_cannot_read_tasks_or_drafts_by_id(
    client: TestClient, admin_user: User, doctor_user: User, db_session: Session
) -> None:
    _encounter, approved = _approve(client, admin_user, doctor_user)
    other = _other_doctor(db_session)
    task = _post_action(client, doctor_user, approved["workflow_id"], _task_payload())
    draft = _post_action(
        client,
        doctor_user,
        approved["workflow_id"],
        {
            "action_type": "generate_patient_communication_draft",
            "communication_type": "patient_message",
            "subject": "Hello",
            "body": "This draft is only for the assigned doctor.",
        },
    )
    assert task.status_code == 200, task.text
    assert draft.status_code == 200, draft.text

    hidden_task = client.get(
        f"/api/v1/patient-tasks/{task.json()['resource_id']}",
        headers=auth_header(other),
    )
    assert hidden_task.status_code == 404
    assert hidden_task.json()["error_code"] == "patient_task_not_found"
    missing_task = client.get(
        f"/api/v1/patient-tasks/{uuid.uuid4()}",
        headers=auth_header(other),
    )
    assert missing_task.status_code == 404
    assert missing_task.json()["error_code"] == hidden_task.json()["error_code"]

    hidden_draft = client.get(
        f"/api/v1/communication-drafts/{draft.json()['resource_id']}",
        headers=auth_header(other),
    )
    assert hidden_draft.status_code == 404
    assert hidden_draft.json()["error_code"] == "communication_draft_not_found"
    missing_draft = client.get(
        f"/api/v1/communication-drafts/{uuid.uuid4()}",
        headers=auth_header(other),
    )
    assert missing_draft.status_code == 404
    assert missing_draft.json()["error_code"] == hidden_draft.json()["error_code"]

    task_page = client.get("/api/v1/patient-tasks", headers=auth_header(other))
    assert task_page.status_code == 200
    assert task.json()["resource_id"] not in {item["id"] for item in task_page.json()["items"]}
    draft_page = client.get("/api/v1/communication-drafts", headers=auth_header(other))
    assert draft_page.status_code == 200
    assert draft.json()["resource_id"] not in {item["id"] for item in draft_page.json()["items"]}

    own_tasks = client.get("/api/v1/patient-tasks", headers=auth_header(doctor_user))
    assert task.json()["resource_id"] in {item["id"] for item in own_tasks.json()["items"]}
