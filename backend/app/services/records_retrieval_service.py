"""Phase 4 Records Retrieval Service.

Replaces the Phase 3 mock for the production graph:

    RecordsRetrievalNode
        -> RecordsRetrievalService Protocol
        -> RealRecordsRetrievalService
        -> EncounterService.get_scoped_encounter()   # authorize FIRST
        -> existing / focused repository methods
        -> PostgreSQL

This service is retrieval-only. It does not diagnose, recommend, summarize
clinically, write domain rows, or emit a dedicated audit event (confirmed
Phase 4 decision: ``workflow.started`` remains the lifecycle record).
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import cast

from sqlalchemy.orm import Session

from app.core.exceptions import (
    IntakeRecordNotFoundError,
    InvalidWorkflowStateError,
    PatientNotFoundError,
)
from app.core.logging import get_logger
from app.db import session as db_session
from app.models.appointment import Appointment
from app.models.enums import ClinicalDocumentStatus
from app.models.intake_record import IntakeRecord
from app.models.user import User
from app.orchestration.state import (
    AppointmentContext,
    ClinicalDocumentContext,
    EncounterContext,
    IntakeContext,
    PatientContext,
    RecordsRetrievalResult,
    SourceRecordMetadata,
    WorkflowState,
)
from app.repositories.appointment_repository import AppointmentRepository
from app.repositories.clinical_document_repository import (
    ClinicalDocumentMetadataRow,
    ClinicalDocumentRepository,
)
from app.repositories.intake_record_repository import IntakeRecordRepository
from app.repositories.patient_repository import PatientDemographicRow, PatientRepository
from app.repositories.user_repository import UserRepository
from app.services.encounter_service import EncounterService

logger = get_logger(__name__)

# Hard cap so a single encounter cannot dump an unbounded collection into
# checkpointed graph state. An encounter in this system is not expected to
# approach this size; overflowing it is logged, not silently fabricated.
MAX_COLLECTION_SIZE = 100

_SOURCE_POSTGRESQL = "postgresql"
_SUMMARY = "encounter-scoped records retrieved"


class RealRecordsRetrievalService:
    """Authorize against the assigned encounter, then load associated rows.

    Session handling matches ``intake_node``: the compiled graph is
    process-scoped and cannot close over a request-scoped ``Session``, so
    each ``retrieve()`` opens a short-lived sync session via
    ``SessionLocal`` (looked up at call time so tests can monkeypatch it)
    unless a factory is injected for isolated tests.
    """

    def __init__(self, session_factory: Callable[[], Session] | None = None) -> None:
        self._session_factory = session_factory

    def retrieve(self, state: WorkflowState) -> RecordsRetrievalResult:
        started = time.perf_counter()
        encounter_id = _require_uuid(state.get("encounter_id"), "encounter_id")
        actor_id = _require_uuid(state.get("actor_id"), "actor_id")
        intake_id = _require_uuid(state.get("intake_id"), "intake_id")
        workflow_id = state.get("workflow_id")

        owns_session = self._session_factory is None
        session = self._open_session()
        try:
            result = self._retrieve_authorized(
                session,
                encounter_id=encounter_id,
                actor_id=actor_id,
                intake_id=intake_id,
            )
        finally:
            if owns_session:
                session.close()

        duration_ms = (time.perf_counter() - started) * 1000
        logger.info(
            "Records retrieval completed (workflow_id=%s, encounter_id=%s, "
            "stage=records_retrieval, outcome=success, document_count=%s, "
            "appointment_count=%s, duration_ms=%.1f)",
            workflow_id,
            encounter_id,
            len(result["clinical_documents"]),
            len(result["appointments"]),
            duration_ms,
        )
        return result

    def _open_session(self) -> Session:
        if self._session_factory is not None:
            return self._session_factory()
        return db_session.SessionLocal()

    def _retrieve_authorized(
        self,
        session: Session,
        *,
        encounter_id: uuid.UUID,
        actor_id: uuid.UUID,
        intake_id: uuid.UUID,
    ) -> RecordsRetrievalResult:
        actor = UserRepository(session).get_by_id(actor_id)
        if actor is None:
            raise InvalidWorkflowStateError("Workflow actor is missing or invalid.")

        # Authorization is a prerequisite for every subsequent query.
        # Reuses the Phase 2 choke point — never a second/weaker rule.
        encounter = EncounterService(session).get_scoped_encounter(encounter_id, current_user=actor)

        patient = PatientRepository(session).get_demographic_by_id(encounter.patient_id)
        if patient is None:
            raise PatientNotFoundError()

        intake = IntakeRecordRepository(session).get_by_id_for_encounter(intake_id, encounter.id)
        if intake is None:
            raise IntakeRecordNotFoundError()

        documents = ClinicalDocumentRepository(session).list_finalized_metadata_for_encounter(
            encounter.id, limit=MAX_COLLECTION_SIZE
        )
        appointments = AppointmentRepository(session).list_for_encounter(
            encounter.id, limit=MAX_COLLECTION_SIZE
        )
        if len(documents) == MAX_COLLECTION_SIZE or len(appointments) == MAX_COLLECTION_SIZE:
            logger.warning(
                "Records retrieval collection cap reached (encounter_id=%s, "
                "document_count=%s, appointment_count=%s, cap=%s)",
                encounter.id,
                len(documents),
                len(appointments),
                MAX_COLLECTION_SIZE,
            )

        return _assemble_result(
            patient=patient,
            encounter_id=encounter.id,
            encounter_patient_id=encounter.patient_id,
            assigned_doctor_id=encounter.assigned_doctor_id,
            encounter_status=encounter.status.value,
            encounter_reason=encounter.reason,
            encounter_created_at=encounter.created_at,
            intake_id=intake.id,
            intake_encounter_id=intake.encounter_id,
            intake_fields=cast(dict[str, object], intake.structured_fields),
            intake_validation_status=intake.validation_status.value,
            intake_created_at=intake.created_at,
            documents=documents,
            appointments=appointments,
        )

    def load_authorized_snapshot(
        self,
        session: Session,
        *,
        encounter_id: uuid.UUID,
        actor: User,
        limit: int,
    ) -> EncounterRecordsSnapshot:
        """Authorize the encounter, then load the same bounded collections
        ``retrieve`` uses, plus every intake row for that encounter.

        The workflow path still requires the single intake id stored on
        the graph. This entry point is for callers that already hold an
        authenticated ``User`` and an encounter id. It does not open a
        session, commit, or write an audit event.
        """

        if not isinstance(actor, User) or not actor.is_active:
            raise InvalidWorkflowStateError("Workflow actor is missing or invalid.")

        bounded = min(max(limit, 1), MAX_COLLECTION_SIZE)
        encounter = EncounterService(session).get_scoped_encounter(
            encounter_id, current_user=actor
        )
        patient = PatientRepository(session).get_demographic_by_id(encounter.patient_id)
        if patient is None:
            raise PatientNotFoundError()

        intakes, _total = IntakeRecordRepository(session).list_for_encounter(
            encounter.id, limit=bounded, offset=0
        )
        documents = ClinicalDocumentRepository(session).list_finalized_metadata_for_encounter(
            encounter.id, limit=bounded
        )
        appointments = AppointmentRepository(session).list_for_encounter(
            encounter.id, limit=bounded
        )
        if len(intakes) == bounded or len(documents) == bounded or len(appointments) == bounded:
            logger.warning(
                "Encounter snapshot collection cap reached (encounter_id=%s, cap=%s)",
                encounter.id,
                bounded,
            )

        return EncounterRecordsSnapshot(
            patient_id=patient.id,
            first_name=patient.first_name,
            last_name=patient.last_name,
            date_of_birth=patient.date_of_birth,
            sex=patient.sex,
            encounter_id=encounter.id,
            encounter_patient_id=encounter.patient_id,
            assigned_doctor_id=encounter.assigned_doctor_id,
            encounter_status=encounter.status.value,
            encounter_reason=encounter.reason,
            encounter_created_at=encounter.created_at,
            encounter_updated_at=encounter.updated_at,
            intakes=tuple(_intake_snapshot(row) for row in intakes),
            documents=tuple(_document_snapshot(row) for row in documents),
            appointments=tuple(_appointment_snapshot(row) for row in appointments),
            retrieved_at=datetime.now(UTC),
        )


def _require_uuid(value: object, field_name: str) -> uuid.UUID:
    if value is None or value == "":
        raise InvalidWorkflowStateError(f"Workflow state is missing {field_name}.")
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError) as exc:
        raise InvalidWorkflowStateError(
            f"Workflow state contains an invalid {field_name}."
        ) from exc


def _iso(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.isoformat()


def _assemble_result(
    *,
    patient: PatientDemographicRow,
    encounter_id: uuid.UUID,
    encounter_patient_id: uuid.UUID,
    assigned_doctor_id: uuid.UUID,
    encounter_status: str,
    encounter_reason: str,
    encounter_created_at: datetime,
    intake_id: uuid.UUID,
    intake_encounter_id: uuid.UUID,
    intake_fields: dict[str, object],
    intake_validation_status: str,
    intake_created_at: datetime,
    documents: list[ClinicalDocumentMetadataRow],
    appointments: list[Appointment],
) -> RecordsRetrievalResult:
    patient_context = PatientContext(
        id=str(patient.id),
        first_name=patient.first_name,
        last_name=patient.last_name,
        date_of_birth=patient.date_of_birth.isoformat(),
        sex=patient.sex,
    )
    encounter_context = EncounterContext(
        id=str(encounter_id),
        patient_id=str(encounter_patient_id),
        assigned_doctor_id=str(assigned_doctor_id),
        status=encounter_status,
        reason=encounter_reason,
        created_at=_iso(encounter_created_at),
    )
    intake_context = IntakeContext(
        id=str(intake_id),
        encounter_id=str(intake_encounter_id),
        structured_fields=intake_fields,
        validation_status=intake_validation_status,
        created_at=_iso(intake_created_at),
    )
    document_contexts = [_document_context(row) for row in documents]
    appointment_contexts = [_appointment_context(row) for row in appointments]

    source_metadata: list[SourceRecordMetadata] = [
        SourceRecordMetadata(
            source_type="patient",
            source_id=patient_context["id"],
            record_type="patient",
        ),
        SourceRecordMetadata(
            source_type="encounter", source_id=encounter_context["id"], record_type="encounter"
        ),
        SourceRecordMetadata(
            source_type="intake_record", source_id=intake_context["id"], record_type="intake_record"
        ),
    ]
    source_metadata.extend(
        SourceRecordMetadata(
            source_type="clinical_document",
            source_id=item["id"],
            record_type="clinical_document",
        )
        for item in document_contexts
    )
    source_metadata.extend(
        SourceRecordMetadata(
            source_type="appointment",
            source_id=item["id"],
            record_type="appointment",
        )
        for item in appointment_contexts
    )

    return RecordsRetrievalResult(
        mock=False,
        summary=_SUMMARY,
        source=_SOURCE_POSTGRESQL,
        retrieved_at=datetime.now(UTC).isoformat(),
        patient_context=patient_context,
        encounter_context=encounter_context,
        intake_context=intake_context,
        clinical_documents=document_contexts,
        appointments=appointment_contexts,
        source_metadata=source_metadata,
    )


def _document_context(row: ClinicalDocumentMetadataRow) -> ClinicalDocumentContext:
    if row.status is not ClinicalDocumentStatus.FINALIZED:
        raise RuntimeError("Non-finalized document leaked into retrieval assembly.")
    return ClinicalDocumentContext(
        id=str(row.id),
        encounter_id=str(row.encounter_id),
        document_type=row.document_type.value,
        status=row.status.value,
        created_at=_iso(row.created_at),
    )


def _appointment_context(row: Appointment) -> AppointmentContext:
    if row.encounter_id is None:
        raise RuntimeError("Unscoped appointment leaked into retrieval assembly.")
    return AppointmentContext(
        id=str(row.id),
        encounter_id=str(row.encounter_id),
        scheduled_start=_iso(row.scheduled_start),
        scheduled_end=_iso(row.scheduled_end),
        status=row.status.value,
        reason=row.reason,
    )


@dataclass(frozen=True)
class RetrievedIntake:
    """One authorized intake row. ``recorded_by_id`` is omitted."""

    id: uuid.UUID
    encounter_id: uuid.UUID
    structured_fields: dict[str, object]
    validation_status: str
    created_at: datetime


@dataclass(frozen=True)
class RetrievedDocumentMetadata:
    """Finalized document metadata. Document body is not selected."""

    id: uuid.UUID
    encounter_id: uuid.UUID
    document_type: str
    status: str
    created_at: datetime


@dataclass(frozen=True)
class RetrievedAppointment:
    id: uuid.UUID
    encounter_id: uuid.UUID
    doctor_id: uuid.UUID
    scheduled_start: datetime
    scheduled_end: datetime
    status: str
    reason: str


@dataclass(frozen=True)
class EncounterRecordsSnapshot:
    """Minimum encounter chart loaded through the Phase 4 repositories."""

    patient_id: uuid.UUID
    first_name: str
    last_name: str
    date_of_birth: date
    sex: str
    encounter_id: uuid.UUID
    encounter_patient_id: uuid.UUID
    assigned_doctor_id: uuid.UUID
    encounter_status: str
    encounter_reason: str
    encounter_created_at: datetime
    encounter_updated_at: datetime
    intakes: tuple[RetrievedIntake, ...]
    documents: tuple[RetrievedDocumentMetadata, ...]
    appointments: tuple[RetrievedAppointment, ...]
    retrieved_at: datetime


def _intake_snapshot(row: IntakeRecord) -> RetrievedIntake:
    return RetrievedIntake(
        id=row.id,
        encounter_id=row.encounter_id,
        structured_fields=dict(row.structured_fields),
        validation_status=row.validation_status.value,
        created_at=row.created_at,
    )


def _document_snapshot(row: ClinicalDocumentMetadataRow) -> RetrievedDocumentMetadata:
    if row.status is not ClinicalDocumentStatus.FINALIZED:
        raise RuntimeError("Non-finalized document leaked into retrieval assembly.")
    return RetrievedDocumentMetadata(
        id=row.id,
        encounter_id=row.encounter_id,
        document_type=row.document_type.value,
        status=row.status.value,
        created_at=row.created_at,
    )


def _appointment_snapshot(row: Appointment) -> RetrievedAppointment:
    if row.encounter_id is None:
        raise RuntimeError("Unscoped appointment leaked into retrieval assembly.")
    return RetrievedAppointment(
        id=row.id,
        encounter_id=row.encounter_id,
        doctor_id=row.doctor_id,
        scheduled_start=row.scheduled_start,
        scheduled_end=row.scheduled_end,
        status=row.status.value,
        reason=row.reason,
    )
