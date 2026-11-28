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


# --- Phase 12: patient record extensions -----------------------------------


def create_medication_record(
    client: TestClient, headers: dict[str, str], *, patient_id: str, **overrides: Any
) -> dict:
    payload: dict[str, Any] = {
        "patient_id": patient_id,
        "encounter_id": None,
        "name": "Metformin",
        "strength": "500 mg",
        "dose": "1 tablet",
        "route": "oral",
        "frequency": "twice daily",
        "indication": "Type 2 diabetes",
        "status": "active",
        "start_date": "2026-01-15",
        "end_date": None,
        "prescribed_by_id": None,
        "notes": None,
    }
    payload.update(overrides)
    response = client.post("/api/v1/medication-records", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def upload_patient_file(
    client: TestClient,
    headers: dict[str, str],
    *,
    patient_id: str,
    filename: str = "prescription.pdf",
    content: bytes = b"%PDF-1.4 synthetic test object",
    content_type: str = "application/pdf",
    **overrides: Any,
) -> dict:
    fields: dict[str, Any] = {
        "category": "medication",
        "encounter_id": "",
        "description": "",
        "original_filename": filename,
    }
    fields.update(overrides)
    fields = {key: value for key, value in fields.items() if value not in ("", None)}
    response = client.post(
        f"/api/v1/patients/{patient_id}/files",
        headers=headers,
        files={"file": (filename, content, content_type)},
        data=fields,
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_invoice(
    client: TestClient, headers: dict[str, str], *, patient_id: str, **overrides: Any
) -> dict:
    payload: dict[str, Any] = {
        "patient_id": patient_id,
        "encounter_id": None,
        "currency": "USD",
        "due_date": (datetime.now(UTC) + timedelta(days=30)).date().isoformat(),
        "tax_minor": 0,
        "notes": None,
        "lines": [{"description": "Consultation", "quantity": 1, "unit_price_minor": 15000}],
    }
    payload.update(overrides)
    response = client.post("/api/v1/invoices", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def post_payment(
    client: TestClient, headers: dict[str, str], *, invoice_id: str, **overrides: Any
) -> dict:
    payload: dict[str, Any] = {
        "amount_minor": 5000,
        "method": "card",
        "reference": "receipt-1",
    }
    payload.update(overrides)
    response = client.post(f"/api/v1/invoices/{invoice_id}/payments", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def create_counselling_session(
    client: TestClient,
    headers: dict[str, str],
    *,
    patient_id: str,
    counsellor_id: str,
    **overrides: Any,
) -> dict:
    payload: dict[str, Any] = {
        "patient_id": patient_id,
        "encounter_id": None,
        "topic": "Metformin administration",
        "category": "medication",
        "format": "in_person",
        "session_date": datetime.now(UTC).isoformat(),
        "duration_minutes": 15,
        "counsellor_id": counsellor_id,
        "summary": "Explained timing, storage, and what to do about a missed dose.",
        "understanding": "understood",
        "materials_provided": "Patient leaflet",
        "follow_up_required": False,
        "follow_up_notes": None,
    }
    payload.update(overrides)
    response = client.post("/api/v1/counselling-sessions", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def current_version(client: TestClient, url: str, headers: dict[str, str]) -> int:
    """The record's current ``version`` as ``headers``' user sees it (AUD-050).

    Edits must name the version they were made against. When the caller cannot
    read the record (a 403/404 path) the first version is used: the request is
    refused before the version is ever compared.
    """

    response = client.get(url, headers=headers)
    if response.status_code != 200:
        return 1
    return int(response.json().get("version", 1))
