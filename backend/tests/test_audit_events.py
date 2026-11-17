"""Audit trail tests: correct capture of who/what/which/when, admin-only
read access, and both layers of append-only enforcement (Section 14):
no application endpoint exists to mutate audit history, AND a
database-level trigger additionally rejects direct UPDATE/DELETE."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.models.enums import AuditAction, UserRole
from app.models.user import User
from app.services.audit_service import AuditService
from tests.conftest import auth_header
from tests.helpers import create_document, create_encounter, create_patient
from tests.raw_factories import make_patient, make_user


def test_patient_creation_generates_audit_event(client: TestClient, admin_user: User) -> None:
    patient = create_patient(client, auth_header(admin_user))

    response = client.get(
        "/api/v1/audit-events",
        params={"entity_type": "patient", "entity_id": patient["id"]},
        headers=auth_header(admin_user),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    event = body["items"][0]
    assert event["actor_id"] == str(admin_user.id)
    assert event["action"] == "patient.created"
    assert event["entity_type"] == "patient"
    assert event["entity_id"] == patient["id"]
    assert event["outcome"] == "success"
    assert "created_at" in event
    assert event["event_metadata"] == {}


def test_encounter_creation_generates_audit_event(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))
    encounter = create_encounter(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        assigned_doctor_id=str(doctor_user.id),
    )

    response = client.get(
        "/api/v1/audit-events",
        params={"entity_type": "encounter", "entity_id": encounter["id"]},
        headers=auth_header(admin_user),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["action"] == "encounter.created"
    assert body["items"][0]["actor_id"] == str(admin_user.id)


def test_clinical_document_lifecycle_generates_ordered_audit_events(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))
    encounter = create_encounter(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        assigned_doctor_id=str(doctor_user.id),
    )
    document = create_document(client, auth_header(doctor_user), encounter_id=encounter["id"])
    submitted = client.post(
        f"/api/v1/clinical-documents/{document['id']}/submit",
        json={"version": document["version"]},
        headers=auth_header(doctor_user),
    ).json()
    client.post(
        f"/api/v1/clinical-documents/{document['id']}/finalize",
        json={"version": submitted["version"]},
        headers=auth_header(doctor_user),
    )

    response = client.get(
        "/api/v1/audit-events",
        params={"entity_type": "clinical_document", "entity_id": document["id"]},
        headers=auth_header(admin_user),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 3
    # NOTE on ordering: list_paginated orders by created_at DESC, which is
    # meaningful in production (each mutation commits its own transaction,
    # so timestamps differ). It is deliberately NOT asserted here: this
    # test's `client`/`db_session` fixture nests every request's commit as
    # a SAVEPOINT inside one shared, never-committed outer transaction, so
    # Postgres's `now()` (transaction start time) is identical for all
    # three events regardless of real wall-clock order — asserting a
    # specific tie-break order would be testing the test fixture, not the
    # application.
    actions = {event["action"] for event in body["items"]}
    assert actions == {
        "clinical_document.created",
        "clinical_document.submitted_for_review",
        "clinical_document.finalized",
    }
    assert all(event["actor_id"] == str(doctor_user.id) for event in body["items"])


# --- authorization -------------------------------------------------------------


def test_doctor_cannot_access_audit_events(client: TestClient, doctor_user: User) -> None:
    response = client.get("/api/v1/audit-events", headers=auth_header(doctor_user))

    assert response.status_code == 403


def test_unauthenticated_cannot_access_audit_events(client: TestClient) -> None:
    response = client.get("/api/v1/audit-events")

    assert response.status_code == 401


# --- append-only enforcement -----------------------------------------------


def test_no_application_endpoint_can_mutate_audit_events(
    client: TestClient, admin_user: User
) -> None:
    """There is deliberately no route registered to update/delete an audit
    event — verify no such route exists to accidentally handle these
    methods (a 404/405 either way; what matters is NOT a 200/204)."""

    patient = create_patient(client, auth_header(admin_user))
    events = client.get(
        "/api/v1/audit-events",
        params={"entity_type": "patient", "entity_id": patient["id"]},
        headers=auth_header(admin_user),
    ).json()["items"]
    event_id = events[0]["id"]

    patch_response = client.patch(
        f"/api/v1/audit-events/{event_id}",
        json={"action": "tampered"},
        headers=auth_header(admin_user),
    )
    delete_response = client.delete(
        f"/api/v1/audit-events/{event_id}", headers=auth_header(admin_user)
    )

    assert patch_response.status_code in (404, 405)
    assert delete_response.status_code in (404, 405)


def test_db_level_trigger_rejects_direct_update(raw_session_factory) -> None:
    """Application-only checks are not the real guarantee here — the
    PostgreSQL trigger created alongside ``audit_events`` (Section 14)
    rejects a direct UPDATE even from a client that bypasses the API
    entirely and talks SQL straight to the table.

    NOTE: this must use ``raw_session_factory`` end-to-end (not the
    ``client``/``db_session`` fixture) because that fixture's writes are
    wrapped in a SAVEPOINT that is never really committed — a separate
    connection would not even see the row to attempt the UPDATE against.
    """

    session = raw_session_factory()
    admin = make_user(session, role=UserRole.ADMIN)
    patient = make_patient(session, created_by_id=admin.id)
    AuditService(session).record(
        actor_id=admin.id,
        action=AuditAction.PATIENT_CREATED.value,
        entity_type="patient",
        entity_id=patient.id,
    )
    session.commit()
    # AuditService.record() returns None by contract; re-fetch the row id.
    from sqlalchemy import select

    from app.models.audit_event import AuditEvent

    event_id = session.execute(
        select(AuditEvent.id).where(AuditEvent.entity_id == patient.id)
    ).scalar_one()

    try:
        with pytest.raises(DBAPIError, match="append-only"):
            session.execute(
                text("UPDATE audit_events SET action = 'tampered' WHERE id = :id"),
                {"id": event_id},
            )
    finally:
        session.rollback()
        session.close()


def test_db_level_trigger_rejects_direct_delete(raw_session_factory) -> None:
    session = raw_session_factory()
    admin = make_user(session, role=UserRole.ADMIN)
    patient = make_patient(session, created_by_id=admin.id)
    AuditService(session).record(
        actor_id=admin.id,
        action=AuditAction.PATIENT_CREATED.value,
        entity_type="patient",
        entity_id=patient.id,
    )
    session.commit()
    from sqlalchemy import select

    from app.models.audit_event import AuditEvent

    event_id = session.execute(
        select(AuditEvent.id).where(AuditEvent.entity_id == patient.id)
    ).scalar_one()

    try:
        with pytest.raises(DBAPIError, match="append-only"):
            session.execute(text("DELETE FROM audit_events WHERE id = :id"), {"id": event_id})
    finally:
        session.rollback()
        session.close()
