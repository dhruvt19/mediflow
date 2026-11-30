"""Unit tests for explicit interview → encounter intake transfer (R8)."""

from __future__ import annotations

import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.core.exceptions import InvalidIntakeStateError, PermissionDeniedError
from app.models.enums import PatientIntakeSessionStatus, UserRole
from app.services.patient_intake_service import PatientIntakeService


def test_structured_fields_map_chief_concern_and_plan_answers() -> None:
    fields = PatientIntakeService._structured_fields_from_session(
        {
            "known_information": {
                "symptom_intake": {"chief_concern": "  Headache  "},
                "known_allergies": "NKDA",
                "current_medications": "lisinopril 10 mg",
            }
        }
    )
    assert fields == {
        "chief_complaint": "Headache",
        "allergies": "NKDA",
        "current_medications": "lisinopril 10 mg",
    }


def test_every_answered_interview_field_reaches_the_visit() -> None:
    fields = PatientIntakeService._structured_fields_from_session(
        {
            "known_information": {
                "symptom_intake": {"chief_concern": "Shaky and sweaty"},
                "symptom_onset": "It started this morning around 7 am.",
                "symptom_duration": " About two hours. ",
                "associated_symptoms": ["dizziness", "racing heart"],
                "known_allergies": "No known allergies.",
                "current_medications": "Insulin glargine 20 units at night.",
                "patient_concerns": "",
                "unrelated_field": "never copied",
            }
        }
    )
    assert fields == {
        "chief_complaint": "Shaky and sweaty",
        "symptom_onset": "It started this morning around 7 am.",
        "symptom_duration": "About two hours.",
        "associated_symptoms": "dizziness, racing heart",
        "allergies": "No known allergies.",
        "current_medications": "Insulin glargine 20 units at night.",
    }


def test_doctor_cannot_transfer() -> None:
    service = PatientIntakeService.__new__(PatientIntakeService)
    doctor = SimpleNamespace(id=uuid.uuid4(), role=UserRole.DOCTOR)
    with pytest.raises(PermissionDeniedError):
        service.transfer_to_encounter(uuid.uuid4(), uuid.uuid4(), current_user=doctor)


def test_incomplete_session_cannot_transfer(monkeypatch: pytest.MonkeyPatch) -> None:
    service = PatientIntakeService.__new__(PatientIntakeService)
    admin = SimpleNamespace(id=uuid.uuid4(), role=UserRole.ADMIN)
    record = SimpleNamespace(
        status=PatientIntakeSessionStatus.READY_FOR_REVIEW,
        patient_id=uuid.uuid4(),
        encounter_id=None,
        state={},
        version=1,
        id=uuid.uuid4(),
    )
    monkeypatch.setattr(service, "_get_scoped_session", lambda *a, **k: record)
    with pytest.raises(InvalidIntakeStateError):
        service.transfer_to_encounter(record.id, uuid.uuid4(), current_user=admin)


def test_cross_patient_transfer_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    service = PatientIntakeService.__new__(PatientIntakeService)
    admin = SimpleNamespace(id=uuid.uuid4(), role=UserRole.ADMIN)
    patient_a = uuid.uuid4()
    record = SimpleNamespace(
        status=PatientIntakeSessionStatus.COMPLETED,
        patient_id=patient_a,
        encounter_id=None,
        state={"known_information": {"symptom_intake": {"chief_concern": "Headache"}}},
        version=1,
        id=uuid.uuid4(),
    )
    encounter = SimpleNamespace(
        id=uuid.uuid4(),
        patient_id=uuid.uuid4(),
        status=SimpleNamespace(value="scheduled"),
    )
    # Make status membership work with ACTIVE set of enums
    from app.models.enums import EncounterStatus

    encounter.status = EncounterStatus.SCHEDULED
    monkeypatch.setattr(service, "_get_scoped_session", lambda *a, **k: record)
    service._encounters = MagicMock()
    service._encounters.get_scoped_encounter.return_value = encounter
    with pytest.raises(PermissionDeniedError, match="different patient's encounter"):
        service.transfer_to_encounter(record.id, encounter.id, current_user=admin)
