"""Phase 3 orchestration API schemas.

Workflow status here is ORCHESTRATION status, not a second clinical state
machine (spec Section 22): ``ClinicalDocument`` status remains entirely
governed by Phase 2's ``ClinicalDocumentService``. No raw LangGraph
object (``StateSnapshot``, checkpoint dict, etc.) is ever returned
directly from an endpoint — everything here is an explicit Pydantic model.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field

from app.orchestration.state import ReviewDecision

# Re-exported so API consumers of this schema module see one clear name;
# the value set is defined once, in the orchestration layer, and shared
# with the graph/node code that interprets the same decision.
__all__ = [
    "DocumentRevisionPublic",
    "HumanReviewRequestPublic",
    "ReviewDecision",
    "WorkflowPublic",
    "WorkflowResumeRequest",
    "WorkflowStartRequest",
    "WorkflowStatus",
]


class WorkflowStatus(str, Enum):
    """Stable, API-facing orchestration status (spec Section 22).

    ``CREATED``/``RUNNING`` are included for completeness/documentation —
    Phase 3's mocked nodes execute synchronously and instantly, so a
    workflow observed via the API is virtually always already
    ``WAITING_FOR_HUMAN_REVIEW`` or a terminal status by the time a
    response is built. Later phases with genuinely long-running nodes
    (real LLM calls, real retrieval) may observe these intermediate
    values more often.
    """

    CREATED = "created"
    RUNNING = "running"
    WAITING_FOR_HUMAN_REVIEW = "waiting_for_human_review"
    COMPLETED = "completed"
    REJECTED = "rejected"
    FAILED = "failed"


class WorkflowStartRequest(BaseModel):
    """Payload to start a Phase 3 workflow for an existing encounter."""

    encounter_id: uuid.UUID


class WorkflowResumeRequest(BaseModel):
    """Payload for a human reviewer's decision on a paused workflow (spec
    Section 13). ``rejection_reason`` is required when rejecting (enforced
    in ``WorkflowOrchestrationService``, mirroring the Phase 2
    ``ClinicalDocumentService.reject`` requirement)."""

    decision: ReviewDecision
    rejection_reason: str | None = Field(default=None, min_length=1, max_length=2000)
    regenerate: bool = False
    # Legacy clients can review round zero. Later rounds must identify the
    # draft they reviewed rather than silently applying a stale regeneration.
    expected_regeneration_attempt: int = Field(default=0, ge=0)


class HumanReviewRequestPublic(BaseModel):
    """Safe, explicit mirror of the LangGraph interrupt payload — never
    the raw ``Interrupt`` object itself."""

    type: str
    workflow_id: uuid.UUID
    encounter_id: uuid.UUID
    clinical_document_id: uuid.UUID | None
    message: str


class DocumentationSectionPublic(BaseModel):
    name: str
    text: str
    provenance: str
    citation_ids: list[str] = Field(default_factory=list)
    patient_source_ids: list[str] = Field(default_factory=list)


class CitedPassagePublic(BaseModel):
    """Which exact knowledge passage a revision cited (AUD-021).

    ``content_sha256`` pins the cited text; compare it with the live passage
    to see whether the source changed since the draft was written.
    """

    chunk_id: str
    document_id: str = ""
    title: str = ""
    section: str = ""
    version: str = ""
    source_reference: str = ""
    content_sha256: str = ""
    index_generation: str = ""


class DocumentationDraftPublic(BaseModel):
    """Review DTO for the generated draft. Not a ClinicalDocument."""

    document_type: str
    content: str
    sections: list[DocumentationSectionPublic] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    document_insufficient: bool = False
    prompt_version: str | None = None
    llm_model: str | None = None
    #: AUD-051: provider and SHA-256 of the prompt template that produced it.
    llm_provider: str | None = None
    prompt_sha256: str | None = None


class KnowledgePassagePublic(BaseModel):
    chunk_id: str
    document_id: str
    title: str
    section: str
    version: str
    source_reference: str
    final_rank: int | None = None


class KnowledgeEvidencePublic(BaseModel):
    evidence_found: bool
    query: str | None = None
    passages: list[KnowledgePassagePublic] = Field(default_factory=list)


class WorkflowPublic(BaseModel):
    """Public representation of a workflow's orchestration status."""

    workflow_id: uuid.UUID
    encounter_id: uuid.UUID
    status: WorkflowStatus
    current_stage: str | None
    updated_at: datetime | None
    pending_review: HumanReviewRequestPublic | None = None
    clinical_document_id: uuid.UUID | None = None
    documentation_draft: DocumentationDraftPublic | None = None
    knowledge_evidence: KnowledgeEvidencePublic | None = None
    regeneration_attempt: int = 0
    max_regeneration_attempts: int = 2
    regeneration_limit_reached: bool = False
    current_revision_id: uuid.UUID | None = None
    #: The checkpoint implies domain rows that are missing (e.g. after a crash
    #: between the checkpoint and its database writes). GET never repairs
    #: them; ``POST /workflows/{id}/reconcile`` does (BE-17).
    needs_reconciliation: bool = False


class DocumentRevisionPublic(BaseModel):
    """One immutable generated draft version. Not a ClinicalDocument."""

    id: uuid.UUID
    workflow_id: uuid.UUID
    encounter_id: uuid.UUID
    clinical_document_id: uuid.UUID | None
    version_number: int
    generation_attempt: int
    content: str
    document_type: str | None = None
    sections: list[DocumentationSectionPublic] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    document_insufficient: bool = False
    cited_passages: list[CitedPassagePublic] = Field(default_factory=list)
    prompt_version: str | None = None
    llm_model: str | None = None
    #: AUD-051: provider and SHA-256 of the prompt template that produced it.
    llm_provider: str | None = None
    prompt_sha256: str | None = None
    source_revision_id: uuid.UUID | None = None
    reviewer_feedback: str | None = None
    reviewer_id: uuid.UUID | None = None
    created_at: datetime | None = None
