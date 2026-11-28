"""SEC-004: both patient creation paths minimize new, immutable audit events."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.models.audit_event import AuditEvent
from app.repositories.audit_event_repository import AuditEventRepository
from tests.conftest import auth_header


@pytest.mark.parametrize("route", ["administrative", "intake"])
def test_patient_created_minimizes_metadata_and_preserves_history(
    client, admin_user, doctor_user, db_session, route: str
) -> None:
    tag = uuid.uuid4().hex
    payload = {
        "first_name": "Synthetic",
        "last_name": f"Minimization-{tag}",
        "date_of_birth": "1990-01-01",
        "sex": "unspecified",
        "phone_number": f"000-{tag[:20]}",
        "email": f"synthetic-{tag}@example.com",
        "address": "Synthetic address must not enter immutable metadata",
    }
    historical_id = uuid.uuid4()
    # A row written before the audit metadata policy existed (AUD-050): today's
    # AuditService refuses such content, so the legacy row is inserted directly.
    AuditEventRepository(db_session).create(
        actor_id=admin_user.id,
        action="patient.created",
        entity_type="patient",
        entity_id=historical_id,
        event_metadata={"last_name": "Synthetic historical value"},
    )
    historical = db_session.scalar(select(AuditEvent).where(AuditEvent.entity_id == historical_id))
    historical_values = (historical.id, dict(historical.event_metadata), historical.created_at)
    headers = auth_header(admin_user)
    if route == "administrative":
        response = client.post("/api/v1/patients", json=payload, headers=headers)
        assert response.status_code == 201, response.text
        patient_id = response.json()["id"]
    else:
        started = client.post(
            "/api/v1/patient-intake",
            json={
                "reason_for_visit": "Synthetic administrative intake",
                "identity": {
                    k: payload[k]
                    for k in ("first_name", "last_name", "date_of_birth", "phone_number", "email")
                },
            },
            headers=headers,
        )
        assert started.status_code == 201, started.text
        session_id = started.json()["state"]["session_id"]
        response = client.post(
            f"/api/v1/patient-intake/{session_id}/demographics", json=payload, headers=headers
        )
        assert response.status_code == 200, response.text
        patient_id = response.json()["state"]["patient_id"]

    response = client.get(
        "/api/v1/audit-events",
        params={"entity_type": "patient", "entity_id": patient_id},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    events = [e for e in response.json()["items"] if e["action"] == "patient.created"]
    assert len(events) == 1
    event = events[0]
    assert event["entity_id"] == patient_id
    assert event["actor_id"] == str(admin_user.id)
    assert event["entity_type"] == "patient" and event["outcome"] == "success"
    assert event["id"] and event["created_at"]
    assert event["event_metadata"] == {}, "No unrelated patient fields may enter this event"
    assert db_session.get(AuditEvent, uuid.UUID(event["id"])) is not None
    db_session.refresh(historical)
    assert (historical.id, historical.event_metadata, historical.created_at) == historical_values
    assert client.get("/api/v1/audit-events", headers=auth_header(doctor_user)).status_code == 403
