"""Phase 4 unit tests: retrieval result construction without HTTP.

Uses in-memory assembly for minimization / ordering / serialization, and
the Phase 3 mock to prove Protocol compatibility.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from app.core.exceptions import InvalidWorkflowStateError
from app.models.appointment import Appointment
from app.models.enums import AppointmentStatus, ClinicalDocumentStatus, ClinicalDocumentType
from app.orchestration.mocks import MockRecordsRetrievalService
from app.orchestration.state import WorkflowStage, WorkflowState
from app.repositories.clinical_document_repository import ClinicalDocumentMetadataRow
from app.repositories.patient_repository import PatientDemographicRow
from app.services.records_retrieval_service import (
    RealRecordsRetrievalService,
    _assemble_result,
    _require_uuid,
)


def _base_state(*, encounter_id: str | None = None) -> WorkflowState:
    return WorkflowState(
        workflow_id=str(uuid.uuid4()),
        encounter_id=encounter_id if encounter_id is not None else str(uuid.uuid4()),
        patient_id=str(uuid.uuid4()),
        intake_id=str(uuid.uuid4()),
        actor_id=str(uuid.uuid4()),
        clinical_document_id=None,
        current_stage=WorkflowStage.RECORDS_RETRIEVAL.value,
        human_review_decision=None,
        correlation_id=None,
        error=None,
    )


def _patient_row(*, last_name: str = "Doe") -> PatientDemographicRow:
    return PatientDemographicRow(
        id=uuid.uuid4(),
        first_name="Jane",
        last_name=last_name,
        date_of_birth=date(1990, 1, 1),
        sex="female",
    )


def test_assemble_result_is_minimized_and_serializable() -> None:
    patient = _patient_row()
    encounter_id = uuid.uuid4()
    intake_id = uuid.uuid4()
    older = datetime(2026, 1, 1, tzinfo=UTC)
    newer = datetime(2026, 2, 1, tzinfo=UTC)

    documents = [
        ClinicalDocumentMetadataRow(
            id=uuid.uuid4(),
            encounter_id=encounter_id,
            document_type=ClinicalDocumentType.SOAP_NOTE,
            status=ClinicalDocumentStatus.FINALIZED,
            created_at=newer,
        ),
        ClinicalDocumentMetadataRow(
            id=uuid.uuid4(),
            encounter_id=encounter_id,
            document_type=ClinicalDocumentType.REFERRAL_LETTER,
            status=ClinicalDocumentStatus.FINALIZED,
            created_at=older,
        ),
    ]
    first_start = datetime.now(UTC) + timedelta(days=1)
    second_start = first_start + timedelta(hours=2)
    appointments = [
        Appointment(
            id=uuid.uuid4(),
            patient_id=patient.id,
            doctor_id=uuid.uuid4(),
            encounter_id=encounter_id,
            scheduled_start=first_start,
            scheduled_end=first_start + timedelta(minutes=30),
            status=AppointmentStatus.SCHEDULED,
            reason="Follow-up A",
            created_by_id=uuid.uuid4(),
        ),
        Appointment(
            id=uuid.uuid4(),
            patient_id=patient.id,
            doctor_id=uuid.uuid4(),
            encounter_id=encounter_id,
            scheduled_start=second_start,
            scheduled_end=second_start + timedelta(minutes=30),
            status=AppointmentStatus.COMPLETED,
            reason="Follow-up B",
            created_by_id=uuid.uuid4(),
        ),
    ]

    result = _assemble_result(
        patient=patient,
        encounter_id=encounter_id,
        encounter_patient_id=patient.id,
        assigned_doctor_id=uuid.uuid4(),
        encounter_status="in_progress",
        encounter_reason="Synthetic checkup",
        encounter_created_at=older,
        intake_id=intake_id,
        intake_encounter_id=encounter_id,
        intake_fields={"chief_complaint": "Synthetic headache"},
        intake_validation_status="complete",
        intake_created_at=older,
        documents=documents,
        appointments=appointments,
    )

    assert result["mock"] is False
    assert result["source"] == "postgresql"
    dumped = json.dumps(result)
    assert "password" not in dumped
    assert "content" not in dumped
    assert "phone_number" not in dumped
    assert "email" not in dumped
    assert "created_by_id" not in dumped
    assert "rejection_reason" not in dumped

    assert result["patient_context"] is not None
    assert set(result["patient_context"]) == {
        "id",
        "first_name",
        "last_name",
        "date_of_birth",
        "sex",
    }
    assert result["clinical_documents"][0]["status"] == "finalized"
    assert "content" not in result["clinical_documents"][0]
    assert result["appointments"][0]["reason"] == "Follow-up A"
    assert {item["record_type"] for item in result["source_metadata"]} == {
        "patient",
        "encounter",
        "intake_record",
        "clinical_document",
        "appointment",
    }


def test_assemble_result_empty_optional_collections() -> None:
    patient = _patient_row()
    encounter_id = uuid.uuid4()
    result = _assemble_result(
        patient=patient,
        encounter_id=encounter_id,
        encounter_patient_id=patient.id,
        assigned_doctor_id=uuid.uuid4(),
        encounter_status="scheduled",
        encounter_reason="Synthetic",
        encounter_created_at=datetime.now(UTC),
        intake_id=uuid.uuid4(),
        intake_encounter_id=encounter_id,
        intake_fields={"chief_complaint": "Synthetic"},
        intake_validation_status="complete",
        intake_created_at=datetime.now(UTC),
        documents=[],
        appointments=[],
    )

    assert result["clinical_documents"] == []
    assert result["appointments"] == []
    assert [item["record_type"] for item in result["source_metadata"]] == [
        "patient",
        "encounter",
        "intake_record",
    ]


def test_require_uuid_rejects_missing_and_invalid_values() -> None:
    with pytest.raises(InvalidWorkflowStateError):
        _require_uuid(None, "encounter_id")
    with pytest.raises(InvalidWorkflowStateError):
        _require_uuid("not-a-uuid", "encounter_id")


def test_real_service_rejects_invalid_state_before_any_query() -> None:
    def _should_not_open() -> Session:
        raise RuntimeError("session opened")

    service = RealRecordsRetrievalService(session_factory=_should_not_open)
    with pytest.raises(InvalidWorkflowStateError):
        service.retrieve(_base_state(encounter_id="bad"))


def test_mock_and_real_share_result_keys() -> None:
    mock_result = MockRecordsRetrievalService().retrieve(_base_state())
    patient = _patient_row()
    encounter_id = uuid.uuid4()
    real_result = _assemble_result(
        patient=patient,
        encounter_id=encounter_id,
        encounter_patient_id=patient.id,
        assigned_doctor_id=uuid.uuid4(),
        encounter_status="scheduled",
        encounter_reason="Synthetic",
        encounter_created_at=datetime.now(UTC),
        intake_id=uuid.uuid4(),
        intake_encounter_id=encounter_id,
        intake_fields={},
        intake_validation_status="complete",
        intake_created_at=datetime.now(UTC),
        documents=[],
        appointments=[],
    )

    assert mock_result["mock"] is True
    assert real_result["mock"] is False
    assert set(mock_result) == set(real_result)
    assert mock_result["clinical_documents"] == []
    assert mock_result["patient_context"] is None
