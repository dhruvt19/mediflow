"""Typed LangGraph orchestration state for the Phase 3 workflow graph.

IMPORTANT ARCHITECTURAL BOUNDARY (spec Section 7): this is ORCHESTRATION
state, not a second database of record. Phase 2 domain state (Patient,
Encounter, IntakeRecord, ClinicalDocument, AuditEvent) remains the sole
source of truth for clinical data. ``WorkflowState`` stores IDs and small,
explicitly-mocked result payloads — never full ORM entities.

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


class RecordsRetrievalResult(TypedDict):
    """Mock contract for the future Records Retrieval Agent (spec Section
    34 — Phase 4 will implement this same shape for real)."""

    mock: bool
    summary: str
    source: str


class KnowledgeRetrievalResult(TypedDict):
    """Mock contract for the future Knowledge Retrieval Agent (spec
    Section 34 — Phase 5/6 will implement this same shape for real)."""

    mock: bool
    summary: str
    source: str


class DocumentationResult(TypedDict):
    """Mock contract for the future Documentation Agent (spec Section 34
    — Phase 6 will implement this same shape for real).

    Confirmed Phase 3 design decision (spec Section 52.1, Option A): this
    result lives entirely inside LangGraph state. No ``ClinicalDocument``
    row is created or mutated by the node that produces this.
    """

    mock: bool
    content: str


class WorkflowActionResult(TypedDict):
    """Mock contract for the future Workflow Action Agent (spec Section 34
    — Phase 8 will implement this same shape for real, behind an MCP
    Gateway with deterministic action validation)."""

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

    # Domain identifiers (Section 8) — IDs only, never ORM objects.
    workflow_id: str
    encounter_id: str
    patient_id: str
    intake_id: str
    clinical_document_id: str | None

    # Orchestration bookkeeping. Stored as plain strings — see note above.
    current_stage: WorkflowStage
    correlation_id: str | None
    error: str | None

    # Mocked agent outputs (Section 34 contracts).
    records_context: RecordsRetrievalResult
    knowledge_context: KnowledgeRetrievalResult
    documentation_context: DocumentationResult
    workflow_action_result: WorkflowActionResult

    # Human-in-the-loop. Stored as a plain string — see note above.
    human_review_decision: ReviewDecision | None
