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


class IntakeQuestionProposal(BaseModel):
    """Wording for an intake question. Application code decides the target
    field and whether the wording is acceptable; the model only words it."""

    question: str = Field(min_length=1, max_length=1000)


class IntakeAnswerExtraction(BaseModel):
    """Facts the patient **explicitly stated**, and nothing else.

    Every field is optional on purpose: an absent field means the patient did
    not state it, never that the model may infer it.
    """

    stated_value: str | None = Field(default=None, max_length=2000)
    additional_stated_facts: dict[str, str] = Field(default_factory=dict)


class PreVisitSummaryDraft(BaseModel):
    """Structured pre-visit summary produced from authorized evidence.

    Reuses ``DraftSectionOutput`` and ``ClaimedFactOutput`` verbatim so the
    existing grounding cascade (``classify_fact``) applies to these claims
    without any adapter. The model proposes; application code validates every
    claim before it can be presented as clinical fact.
    """

    sections: list[DraftSectionOutput] = Field(default_factory=list)
    claimed_facts: list[ClaimedFactOutput] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    summary_insufficient: bool = False


class DocumentFactExtraction(BaseModel):
    """Facts **explicitly stated** in one finalized clinical document.

    The output is a proposal, never a fact: each entry is verified against the
    document's own text before it may become history. ``source_id`` is ignored
    on input - the application assigns it from the document being read.
    """

    facts: list[ClaimedFactOutput] = Field(default_factory=list)


class ProposalDraft(BaseModel):
    """Untrusted model output for one Phase 11C clinical proposal.

    Deliberately **not** typed as the domain ``ProposalKind``: the model may
    claim any category and it is application code that maps - and may reject -
    that category. ``kind`` is therefore a string here and a domain enum only
    after validation.

    Nothing in this shape can express a state change. There is no ``command``,
    ``action_type`` or ``apply`` field, and none may be added: model output is
    DATA, never an instruction to the application.
    """

    kind: str = Field(min_length=1, max_length=64)
    action: str = Field(min_length=1, max_length=1000)
    rationale: str = Field(default="", max_length=2000)
    #: Source references the model believes support it. Never trusted on
    #: their own - each is checked against the authorized evidence registry.
    evidence_source_ids: list[str] = Field(default_factory=list)
    uncertainty_note: str | None = Field(default=None, max_length=500)


class ProposalDraftBatch(BaseModel):
    """One untrusted generation result: zero or more proposal drafts.

    The count is bounded on purpose (``MAX_PROPOSALS_PER_GENERATION``) so a
    model cannot return an unbounded list. Everything here is untrusted until
    it has passed structural, safety and grounding validation.
    """

    proposals: list[ProposalDraft] = Field(default_factory=list)
