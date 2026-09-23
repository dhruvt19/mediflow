"""Typed MCP tool inputs and outputs.

These models are the only shapes that cross the tool boundary. ORM instances
are not valid outputs. ``extra`` is forbidden so a model cannot smuggle
``user_id``, ``role``, or a mutation flag through arguments.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.mcp.profiles import McpToolName
from app.models.enums import (
    AppointmentStatus,
    ClinicalDocumentStatus,
    ClinicalDocumentType,
    EncounterStatus,
)

MCP_ABSOLUTE_MAX_RESULTS = 50


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class McpProvenance(_StrictModel):
    """Patient-record provenance. Not a hospital-knowledge citation."""

    source_type: str = "postgresql_patient_record"
    resource_id: uuid.UUID
    retrieved_at: datetime
    tool_name: McpToolName

    @field_validator("source_type")
    @classmethod
    def _source_type(cls, value: str) -> str:
        if value != "postgresql_patient_record":
            raise ValueError("source_type is fixed.")
        return value


class GetPatientInput(_StrictModel):
    patient_id: uuid.UUID


class PatientToolResult(_StrictModel):
    patient_id: uuid.UUID
    first_name: str
    last_name: str
    display_name: str
    date_of_birth: date
    sex: str
    phone_number: str
    email: str | None
    provenance: McpProvenance


class GetEncounterInput(_StrictModel):
    encounter_id: uuid.UUID


class EncounterToolResult(_StrictModel):
    encounter_id: uuid.UUID
    patient_id: uuid.UUID
    assigned_doctor_id: uuid.UUID
    status: EncounterStatus
    reason: str
    created_at: datetime
    updated_at: datetime


class GetEncounterResult(_StrictModel):
    encounter: EncounterToolResult
    provenance: McpProvenance


class SearchPatientEncountersInput(_StrictModel):
    patient_id: uuid.UUID
    date_from: date | None = None
    date_to: date | None = None
    status: EncounterStatus | None = None
    limit: int = Field(default=20, ge=1, le=MCP_ABSOLUTE_MAX_RESULTS)

    @model_validator(mode="after")
    def _date_order(self) -> SearchPatientEncountersInput:
        if (
            self.date_from is not None
            and self.date_to is not None
            and self.date_from > self.date_to
        ):
            raise ValueError("date_from must be on or before date_to.")
        return self


class EncounterSearchResult(_StrictModel):
    patient_id: uuid.UUID
    encounters: list[EncounterToolResult]
    provenance: McpProvenance


class GetEncounterRecordsInput(_StrictModel):
    encounter_id: uuid.UUID


class IntakeToolResult(_StrictModel):
    intake_id: uuid.UUID
    encounter_id: uuid.UUID
    structured_fields: dict[str, object]
    validation_status: str
    created_at: datetime


class FinalizedDocumentMetadata(_StrictModel):
    clinical_document_id: uuid.UUID
    encounter_id: uuid.UUID
    document_type: str
    status: str
    created_at: datetime


class AppointmentToolResult(_StrictModel):
    appointment_id: uuid.UUID
    patient_id: uuid.UUID
    doctor_id: uuid.UUID
    encounter_id: uuid.UUID | None
    scheduled_start: datetime
    scheduled_end: datetime
    status: AppointmentStatus
    reason: str


class EncounterRecordsToolResult(_StrictModel):
    patient_id: uuid.UUID
    first_name: str
    last_name: str
    date_of_birth: date
    sex: str
    encounter: EncounterToolResult
    intakes: list[IntakeToolResult]
    clinical_documents: list[FinalizedDocumentMetadata]
    appointments: list[AppointmentToolResult]
    provenance: McpProvenance


class GetClinicalDocumentInput(_StrictModel):
    clinical_document_id: uuid.UUID


class ClinicalDocumentToolResult(_StrictModel):
    clinical_document_id: uuid.UUID
    encounter_id: uuid.UUID
    document_type: ClinicalDocumentType
    status: ClinicalDocumentStatus
    content: str
    created_at: datetime
    provenance: McpProvenance


class GetPatientAppointmentsInput(_StrictModel):
    patient_id: uuid.UUID
    limit: int = Field(default=20, ge=1, le=MCP_ABSOLUTE_MAX_RESULTS)


class PatientAppointmentsToolResult(_StrictModel):
    patient_id: uuid.UUID
    appointments: list[AppointmentToolResult]
    provenance: McpProvenance
