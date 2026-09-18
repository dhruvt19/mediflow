"""Pydantic models for LLM structured output (not API response schemas)."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field

from app.models.enums import ClinicalDocumentType


class KnowledgeQueryOutput(BaseModel):
    query: str = Field(min_length=3, max_length=500)


class FieldProvenance(str, Enum):
    PATIENT_RECORD = "patient_record"
    KNOWLEDGE_EVIDENCE = "knowledge_evidence"
    SYNTHESIS = "synthesis"
    UNAVAILABLE = "unavailable"
    UNKNOWN = "unknown"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    CLINICIAN_REQUIRED = "clinician_required"


class ClaimedFactField(str, Enum):
    ALLERGIES = "allergies"
    MEDICATIONS = "medications"
    VITALS = "vitals"
    LABS = "labs"
    PROCEDURES = "procedures"
    HISTORY = "history"
    OTHER = "other"


class DraftSectionOutput(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    text: str = Field(default="")
    provenance: FieldProvenance
    citation_ids: list[str] = Field(default_factory=list)
    patient_source_ids: list[str] = Field(default_factory=list)


class ClaimedFactOutput(BaseModel):
    field: ClaimedFactField
    value: str = Field(min_length=1, max_length=500)
    source_id: str | None = None


class DocumentationDraftOutput(BaseModel):
    document_type: ClinicalDocumentType = ClinicalDocumentType.SOAP_NOTE
    sections: list[DraftSectionOutput] = Field(min_length=1)
    claimed_facts: list[ClaimedFactOutput] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    document_insufficient: bool = False
