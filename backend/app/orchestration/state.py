"""Typed LangGraph orchestration state for the workflow graph.

IMPORTANT ARCHITECTURAL BOUNDARY (spec Section 7): this is ORCHESTRATION
state, not a second database of record. Phase 2 domain state (Patient,
Encounter, IntakeRecord, ClinicalDocument, AuditEvent) remains the sole
source of truth for clinical data. ``WorkflowState`` stores IDs and small
serializable result payloads — never full ORM entities. Phase 4's
``records_context`` is real, metadata-minimized PostgreSQL data; the
other agent payloads remain mocked.

``WorkflowState`` is a ``TypedDict`` (the typed-state pattern LangGraph's
``StateGraph`` expects) rather than ``dict[str, Any]``, so every field a
node can read or write is explicit and statically checkable.
"""

from __future__ import annotations

from enum import Enum
from typing import Literal, TypedDict


class WorkflowStage(str, Enum):
    """Stable, descriptive stage identifiers (spec Section 11). These are
    also used as the LangGraph node names, so they must not be renamed
    without also updating the compiled graph."""

    INTAKE = "intake"
    RECORDS_RETRIEVAL = "records_retrieval"
    KNOWLEDGE_RETRIEVAL = "knowledge_retrieval"
    DOCUMENTATION = "documentation"
    HUMAN_REVIEW = "human_review"
    WORKFLOW_ACTION = "workflow_action"
    COMPLETED = "completed"
    REJECTED = "rejected"


class ReviewDecision(str, Enum):
    """The only two decisions a human reviewer may return (spec Section
    13). Shared between the API schema layer and the graph/node layer so
    there is exactly one definition of a valid decision."""

    APPROVE = "approve"
    REJECT = "reject"


class PatientContext(TypedDict):
    """Encounter-authorized demographic fields only — no contact details,
    no ``created_by`` / timestamps, no password-adjacent data."""

    id: str
    first_name: str
    last_name: str
    date_of_birth: str
    sex: str


class EncounterContext(TypedDict):
    """Authorized encounter metadata. ``created_by_id`` / ``updated_at``
    are intentionally omitted (data minimization)."""

    id: str
    patient_id: str
    assigned_doctor_id: str
    status: str
    reason: str
    created_at: str


class IntakeContext(TypedDict):
    """The single intake record the workflow was started against.

    ``structured_fields`` is the manually entered intake payload (chief
    complaint, allergies, etc.). ``recorded_by_id`` / ``updated_at`` are
    omitted.
    """

    id: str
    encounter_id: str
    structured_fields: dict[str, object]
    validation_status: str
    created_at: str


class ClinicalDocumentContext(TypedDict):
    """Metadata-only view of a finalized clinical document.

    Confirmed Phase 4 decision: document *text* is never placed in graph
    state / checkpoints. Downstream phases that need content re-fetch it
    from PostgreSQL by ``id``.
    """

    id: str
    encounter_id: str
    document_type: str
    status: str
    created_at: str


class AppointmentContext(TypedDict):
    """Appointments belonging to the authorized encounter only.

    Patient-level appointments with ``encounter_id IS NULL`` are excluded
    (encounter-scoped retrieval). ``patient_id`` / ``doctor_id`` /
    ``created_by_id`` are omitted as redundant or administrative.
    """

    id: str
    encounter_id: str
    scheduled_start: str
    scheduled_end: str
    status: str
    reason: str


class SourceRecordMetadata(TypedDict):
    """Citation-foundation metadata: where a retrieved record originated.

    Phase 4 does not generate citations; this only identifies source type
    and id so later phases can ground documentation against real rows.
    """

    source_type: str
    source_id: str
    record_type: str


class RecordsRetrievalResult(TypedDict):
    """Phase 4 Records Retrieval contract.

    The Phase 3 mock still implements this same ``TypedDict`` (with
    ``mock: True`` and empty/null contexts) so isolated mock tests and
    the ``RecordsRetrievalService`` Protocol stay substitution-compatible.
    Production retrieval sets ``mock: False`` and fills the typed
    contexts from PostgreSQL.
    """

    mock: bool
    summary: str
    source: str
    retrieved_at: str
    patient_context: PatientContext | None
    encounter_context: EncounterContext | None
    intake_context: IntakeContext | None
    clinical_documents: list[ClinicalDocumentContext]
    appointments: list[AppointmentContext]
    source_metadata: list[SourceRecordMetadata]


class KnowledgePassageState(TypedDict, total=False):
    """Citation-ready knowledge passage stored in graph state (Phase 5 fields)."""

    chunk_id: str
    document_id: str
    title: str
    text: str
    section: str
    source: str
    version: str
    effective_date: str
    document_type: str
    category: str
    department: str
    tags: list[str]
    source_reference: str
    semantic_score: float | None
    lexical_score: float | None
    semantic_rank: int | None
    lexical_rank: int | None
    fusion_score: float
    rerank_score: float | None
    final_rank: int
    content_sha256: str
    index_generation: str


class KnowledgeRetrievalResult(TypedDict, total=False):
    """Knowledge Retrieval Agent result (Phase 6). Mock implementations set
    ``mock: True`` and empty passages."""

    mock: bool
    summary: str
    source: str
    query: str
    evidence_found: bool
    passages: list[KnowledgePassageState]
    retrieval_request_id: str | None
    prompt_version: str | None


class DocumentationSectionState(TypedDict, total=False):
    name: str
    text: str
    provenance: str
    citation_ids: list[str]
    patient_source_ids: list[str]


class DocumentationClaimState(TypedDict, total=False):
    field: str
    value: str
    source_id: str | None


class GroundingReportState(TypedDict, total=False):
    """Claims withheld by claim-level grounding, rejected citations and record conflicts."""

    withheld_claims: list[dict[str, str]]
    rejected_citation_ids: list[str]
    record_conflicts: list[str]


class CitedPassageState(TypedDict):
    """Provenance of a cited knowledge passage, kept with each revision (AUD-021)."""

    chunk_id: str
    document_id: str
    title: str
    section: str
    version: str
    source_reference: str
    content_sha256: str
    index_generation: str


class DocumentationResult(TypedDict, total=False):
    """Documentation Agent structured draft (Phase 6). Lives in LangGraph
    state until the assigned doctor approves, at which point
    ``WorkflowOrchestrationService`` persists a ``drafted`` ClinicalDocument.

    The Documentation Agent never writes the ``clinical_documents`` table.
    """

    mock: bool
    content: str
    document_type: str
    sections: list[DocumentationSectionState]
    missing_information: list[str]
    document_insufficient: bool
    claimed_facts: list[DocumentationClaimState]
    prompt_version: str | None
    llm_model: str | None
    llm_provider: str | None
    prompt_sha256: str | None
    generation_attempt: int
    grounding_report: GroundingReportState
    cited_passages: list[CitedPassageState]


class WorkflowActionResult(TypedDict):
    """Result stored by the graph's workflow-action node.

    In production the node is ``ApprovalCompletionService`` (``mock: False``,
    ``action_taken: none``, AUD-037). Real actions are executed by
    ``WorkflowActionService`` on an explicit request after approval, and
    their durable outcome lives in PostgreSQL, not in this checkpoint
    payload. Checkpoints written before AUD-037 carry ``mock: True``.
    """

    mock: bool
    action_taken: Literal["none"]
    summary: str


class HumanReviewRequest(TypedDict):
    """JSON-serializable interrupt payload (spec Section 12.5). Contains
    only identifiers and a human-readable message — never an ORM object,
    never unnecessary clinical content."""

    type: Literal["human_review_required"]
    workflow_id: str
    encounter_id: str
    clinical_document_id: str | None
    message: str


class WorkflowState(TypedDict, total=False):
    """Strongly typed orchestration state threaded through every node.

    Every field is an identifier, a small mocked result payload, or
    orchestration bookkeeping — never a full Phase 2 ORM entity (spec
    Section 7).

    NOTE ON ENUM FIELDS: ``current_stage`` and ``human_review_decision``
    are typed here as the enum for documentation/readability, but nodes
    must always assign the enum's plain ``.value`` string, never the enum
    instance itself. LangGraph's checkpoint serializer stores custom
    (non-builtin) Python types via a msgpack extension that warns
    "Deserializing unregistered type ... this will be blocked in a future
    version" for arbitrary Enum subclasses. Since both enums subclass
    ``str``, storing/reading the plain ``.value`` round-trips through the
    checkpointer as an ordinary JSON/msgpack string with no special
    handling required, and comparisons like ``value ==
    WorkflowStage.REJECTED`` still work correctly because ``str``-Enum
    equality is defined against the underlying string.
    """

    # Domain identifiers (Section 8) - IDs only, never ORM objects.
    workflow_id: str
    encounter_id: str
    patient_id: str
    intake_id: str
    actor_id: str
    clinical_document_id: str | None
    #: Observational only. Carried into LLM logs so an evaluation failure can
    #: be attributed to a dataset case. Never sent to the provider.
    case_id: str | None

    # Orchestration bookkeeping. Stored as plain strings — see note above.
    current_stage: WorkflowStage
    correlation_id: str | None
    error: str | None

    # Agent outputs (Section 34 contracts). Records, knowledge, and
    # documentation are real; workflow_action remains a Phase 8 mock.
    records_context: RecordsRetrievalResult
    knowledge_context: KnowledgeRetrievalResult
    documentation_context: DocumentationResult
    workflow_action_result: WorkflowActionResult

    # Human-in-the-loop. Stored as a plain string — see note above.
    human_review_decision: ReviewDecision | None

    # Phase 7 bounded regeneration. ``regeneration_attempt`` is 0 for the
    # initial draft and increments only after a successful regeneration.
    regeneration_attempt: int
    reviewer_feedback: str | None
    regeneration_limit_reached: bool
    current_revision_id: str | None
