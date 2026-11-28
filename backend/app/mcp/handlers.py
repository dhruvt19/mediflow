"""MCP tool adapters.

Each handler calls an existing application service. None of them open a
SQLAlchemy session, issue SQL, or touch Qdrant or Elasticsearch.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from sqlalchemy.orm import Session

from app.mcp.errors import McpErrorCode, McpToolError
from app.mcp.identity import McpCaller
from app.mcp.profiles import McpToolName
from app.mcp.schemas import (
    AppointmentToolResult,
    ClinicalDocumentToolResult,
    EncounterRecordsToolResult,
    EncounterSearchResult,
    EncounterToolResult,
    FinalizedDocumentMetadata,
    GetClinicalDocumentInput,
    GetEncounterInput,
    GetEncounterRecordsInput,
    GetEncounterResult,
    GetPatientAppointmentsInput,
    GetPatientInput,
    IntakeToolResult,
    McpProvenance,
    PatientAppointmentsToolResult,
    PatientToolResult,
    SearchPatientEncountersInput,
)
from app.models.clinical_document import ClinicalDocument
from app.models.encounter import Encounter
from app.models.enums import AppointmentStatus, EncounterStatus
from app.models.user import User
from app.services.appointment_service import AppointmentService
from app.services.clinical_document_service import ClinicalDocumentService
from app.services.encounter_service import EncounterService
from app.services.patient_service import PatientService
from app.services.records_retrieval_service import (
    EncounterRecordsSnapshot,
    RealRecordsRetrievalService,
)


@dataclass(frozen=True, slots=True)
class McpHandlerContext:
    session: Session
    user: User
    caller: McpCaller
    max_results: int
    retrieved_at: datetime


def handle_get_patient(ctx: McpHandlerContext, payload: GetPatientInput) -> PatientToolResult:
    _enforce_patient_scope(ctx, payload.patient_id)
    patient = PatientService(ctx.session).get_patient(payload.patient_id, current_user=ctx.user)
    display_name = f"{patient.first_name} {patient.last_name}".strip()
    return PatientToolResult(
        patient_id=patient.id,
        first_name=patient.first_name,
        last_name=patient.last_name,
        display_name=display_name,
        date_of_birth=patient.date_of_birth,
        sex=patient.sex,
        phone_number=patient.phone_number,
        email=patient.email,
        provenance=_provenance(ctx, McpToolName.GET_PATIENT, patient.id),
    )


def handle_get_encounter(ctx: McpHandlerContext, payload: GetEncounterInput) -> GetEncounterResult:
    _enforce_encounter_scope(ctx, payload.encounter_id)
    encounter = EncounterService(ctx.session).get_scoped_encounter(
        payload.encounter_id, current_user=ctx.user
    )
    return GetEncounterResult(
        encounter=_encounter_result(encounter),
        provenance=_provenance(ctx, McpToolName.GET_ENCOUNTER, encounter.id),
    )


def handle_search_patient_encounters(
    ctx: McpHandlerContext, payload: SearchPatientEncountersInput
) -> EncounterSearchResult:
    _enforce_result_limit(payload.limit, ctx.max_results)
    _enforce_patient_scope(ctx, payload.patient_id)
    PatientService(ctx.session).get_patient(payload.patient_id, current_user=ctx.user)
    created_from = utc_day_start(payload.date_from) if payload.date_from else None
    created_to = utc_next_day(payload.date_to) if payload.date_to else None
    encounters = EncounterService(ctx.session).list_patient_encounters(
        patient_id=payload.patient_id,
        current_user=ctx.user,
        status=payload.status,
        created_from=created_from,
        created_to=created_to,
        limit=payload.limit,
    )
    return EncounterSearchResult(
        patient_id=payload.patient_id,
        encounters=[_encounter_result(row) for row in encounters],
        provenance=_provenance(ctx, McpToolName.SEARCH_PATIENT_ENCOUNTERS, payload.patient_id),
    )


def handle_get_encounter_records(
    ctx: McpHandlerContext, payload: GetEncounterRecordsInput
) -> EncounterRecordsToolResult:
    _enforce_encounter_scope(ctx, payload.encounter_id)
    snapshot = RealRecordsRetrievalService().load_authorized_snapshot(
        ctx.session,
        encounter_id=payload.encounter_id,
        actor=ctx.user,
        limit=ctx.max_results,
    )
    return _records_result(ctx, snapshot)


def handle_get_clinical_document(
    ctx: McpHandlerContext, payload: GetClinicalDocumentInput
) -> ClinicalDocumentToolResult:
    service = ClinicalDocumentService(ctx.session)
    document: ClinicalDocument | None
    if ctx.caller.encounter_id is None:
        document = service.get_document(payload.clinical_document_id, current_user=ctx.user)
    else:
        # Authorize the workflow encounter before any document lookup. The
        # document query is limited to that encounter, so a missing id and an
        # id that belongs to another encounter are both "no row".
        document = service.get_document_for_encounter(
            payload.clinical_document_id,
            ctx.caller.encounter_id,
            current_user=ctx.user,
        )
        if document is None:
            raise McpToolError(
                McpErrorCode.RESOURCE_SCOPE_VIOLATION,
                _OUTSIDE_SCOPE,
            )
    return ClinicalDocumentToolResult(
        clinical_document_id=document.id,
        encounter_id=document.encounter_id,
        document_type=document.document_type,
        status=document.status,
        content=document.content,
        created_at=document.created_at,
        provenance=_provenance(ctx, McpToolName.GET_CLINICAL_DOCUMENT, document.id),
    )


def handle_get_patient_appointments(
    ctx: McpHandlerContext, payload: GetPatientAppointmentsInput
) -> PatientAppointmentsToolResult:
    _enforce_result_limit(payload.limit, ctx.max_results)
    _enforce_patient_scope(ctx, payload.patient_id)
    PatientService(ctx.session).get_patient(payload.patient_id, current_user=ctx.user)
    appointments, _total = AppointmentService(ctx.session).list_appointments(
        limit=payload.limit,
        offset=0,
        current_user=ctx.user,
        patient_id=payload.patient_id,
    )
    return PatientAppointmentsToolResult(
        patient_id=payload.patient_id,
        appointments=[
            AppointmentToolResult(
                appointment_id=row.id,
                patient_id=row.patient_id,
                doctor_id=row.doctor_id,
                encounter_id=row.encounter_id,
                scheduled_start=row.scheduled_start,
                scheduled_end=row.scheduled_end,
                status=row.status,
                reason=row.reason,
            )
            for row in appointments
        ],
        provenance=_provenance(ctx, McpToolName.GET_PATIENT_APPOINTMENTS, payload.patient_id),
    )


def utc_day_start(value: date) -> datetime:
    return datetime(value.year, value.month, value.day, tzinfo=UTC)


def utc_next_day(value: date) -> datetime:
    return utc_day_start(value) + timedelta(days=1)


def _enforce_result_limit(limit: int, configured_max: int) -> None:
    if limit > configured_max:
        raise McpToolError(
            McpErrorCode.INVALID_ARGUMENT,
            "The result limit exceeds the configured maximum.",
        )


_OUTSIDE_SCOPE = "The requested resource is outside the authorized scope."


def _enforce_encounter_scope(ctx: McpHandlerContext, encounter_id: uuid.UUID) -> None:
    if ctx.caller.encounter_id is None:
        return
    if ctx.caller.encounter_id != encounter_id:
        raise McpToolError(McpErrorCode.RESOURCE_SCOPE_VIOLATION, _OUTSIDE_SCOPE)


def _enforce_patient_scope(ctx: McpHandlerContext, patient_id: uuid.UUID) -> None:
    if ctx.caller.encounter_id is None:
        return
    encounter = EncounterService(ctx.session).get_scoped_encounter(
        ctx.caller.encounter_id, current_user=ctx.user
    )
    if encounter.patient_id != patient_id:
        raise McpToolError(McpErrorCode.RESOURCE_SCOPE_VIOLATION, _OUTSIDE_SCOPE)


def _provenance(
    ctx: McpHandlerContext, tool_name: McpToolName, resource_id: uuid.UUID
) -> McpProvenance:
    return McpProvenance(
        resource_id=resource_id,
        retrieved_at=ctx.retrieved_at,
        tool_name=tool_name,
    )


def _encounter_result(encounter: Encounter) -> EncounterToolResult:
    status = encounter.status
    if not isinstance(status, EncounterStatus):
        raise McpToolError(McpErrorCode.INTERNAL_ERROR, "The tool call could not be completed.")
    return EncounterToolResult(
        encounter_id=encounter.id,
        patient_id=encounter.patient_id,
        assigned_doctor_id=encounter.assigned_doctor_id,
        status=status,
        reason=encounter.reason,
        created_at=encounter.created_at,
        updated_at=encounter.updated_at,
    )


def _records_result(
    ctx: McpHandlerContext, snapshot: EncounterRecordsSnapshot
) -> EncounterRecordsToolResult:
    encounter = EncounterToolResult(
        encounter_id=snapshot.encounter_id,
        patient_id=snapshot.encounter_patient_id,
        assigned_doctor_id=snapshot.assigned_doctor_id,
        status=EncounterStatus(snapshot.encounter_status),
        reason=snapshot.encounter_reason,
        created_at=snapshot.encounter_created_at,
        updated_at=snapshot.encounter_updated_at,
    )
    return EncounterRecordsToolResult(
        patient_id=snapshot.patient_id,
        first_name=snapshot.first_name,
        last_name=snapshot.last_name,
        date_of_birth=snapshot.date_of_birth,
        sex=snapshot.sex,
        encounter=encounter,
        intakes=[
            IntakeToolResult(
                intake_id=row.id,
                encounter_id=row.encounter_id,
                structured_fields=row.structured_fields,
                validation_status=row.validation_status,
                created_at=row.created_at,
            )
            for row in snapshot.intakes
        ],
        clinical_documents=[
            FinalizedDocumentMetadata(
                clinical_document_id=row.id,
                encounter_id=row.encounter_id,
                document_type=row.document_type,
                status=row.status,
                created_at=row.created_at,
            )
            for row in snapshot.documents
        ],
        appointments=[
            AppointmentToolResult(
                appointment_id=row.id,
                patient_id=snapshot.patient_id,
                doctor_id=row.doctor_id,
                encounter_id=row.encounter_id,
                scheduled_start=row.scheduled_start,
                scheduled_end=row.scheduled_end,
                status=AppointmentStatus(row.status),
                reason=row.reason,
            )
            for row in snapshot.appointments
        ],
        provenance=McpProvenance(
            resource_id=snapshot.encounter_id,
            retrieved_at=snapshot.retrieved_at,
            tool_name=McpToolName.GET_ENCOUNTER_RECORDS,
        ),
    )
