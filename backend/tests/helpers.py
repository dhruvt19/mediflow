"""Shared HTTP-level helpers for Phase 2 tests.

These wrap the common "create X via the real API and assert it worked"
setup steps so individual test modules can focus on the behaviour under
test rather than repeating request boilerplate.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient


def unique_str(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def create_patient(client: TestClient, headers: dict[str, str], **overrides: Any) -> dict:
    payload: dict[str, Any] = {
        "first_name": "Jane",
        "last_name": unique_str("Doe"),
        "date_of_birth": "1990-01-01",
        "sex": "female",
        "phone_number": "+1-555-0100",
        "email": None,
        "address": None,
    }
    payload.update(overrides)
    response = client.post("/api/v1/patients", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def create_encounter(
    client: TestClient,
    headers: dict[str, str],
    *,
    patient_id: str,
    assigned_doctor_id: str,
    **overrides: Any,
) -> dict:
    payload: dict[str, Any] = {
        "patient_id": patient_id,
        "assigned_doctor_id": assigned_doctor_id,
        "reason": "Routine checkup",
    }
    payload.update(overrides)
    response = client.post("/api/v1/encounters", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def create_intake(
    client: TestClient, headers: dict[str, str], *, encounter_id: str, **overrides: Any
) -> dict:
    payload: dict[str, Any] = {
        "structured_fields": {"chief_complaint": "Headache", "allergies": "None"},
    }
    payload.update(overrides)
    response = client.post(
        f"/api/v1/encounters/{encounter_id}/intake-records", json=payload, headers=headers
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_document(
    client: TestClient, headers: dict[str, str], *, encounter_id: str, **overrides: Any
) -> dict:
    payload: dict[str, Any] = {
        "document_type": "soap_note",
        "content": "Patient presents with mild headache. No red flags.",
    }
    payload.update(overrides)
    response = client.post(
        f"/api/v1/encounters/{encounter_id}/clinical-documents", json=payload, headers=headers
    )
    assert response.status_code == 201, response.text
    return response.json()


def submit_and_finalize_document(
    client: TestClient, headers: dict[str, str], *, document_id: str
) -> dict:
    """Advance a drafted synthetic document to ``finalized`` (doctor-only)."""

    submitted = client.post(
        f"/api/v1/clinical-documents/{document_id}/submit",
        json={"version": 1},
        headers=headers,
    )
    assert submitted.status_code == 200, submitted.text
    finalized = client.post(
        f"/api/v1/clinical-documents/{document_id}/finalize",
        json={"version": submitted.json()["version"]},
        headers=headers,
    )
    assert finalized.status_code == 200, finalized.text
    return finalized.json()


def create_appointment(
    client: TestClient,
    headers: dict[str, str],
    *,
    patient_id: str,
    doctor_id: str,
    **overrides: Any,
) -> dict:
    start = datetime.now(UTC) + timedelta(days=1)
    end = start + timedelta(minutes=30)
    payload: dict[str, Any] = {
        "patient_id": patient_id,
        "doctor_id": doctor_id,
        "encounter_id": None,
        "scheduled_start": start.isoformat(),
        "scheduled_end": end.isoformat(),
        "reason": "Follow-up",
    }
    payload.update(overrides)
    response = client.post("/api/v1/appointments", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()
