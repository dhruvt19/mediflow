"""LangGraph node functions (spec Section 33: nodes stay thin).

Each node receives the typed ``WorkflowState``, does the minimum work
required, and returns a partial state update dict. No node performs HTTP
handling, authentication, database-connection management, or complex
business rules — authorization for the whole workflow happens once, at
the ``WorkflowOrchestrationService``/API boundary, before the graph is
ever invoked or resumed (spec Section 25: "do not reimplement
authorization logic inside the graph").

RE-EXECUTION SAFETY (spec Sections 12.5 / 54): every node that can run
before the ``human_review`` interrupt (``intake``, ``records_retrieval``,
``knowledge_retrieval``, ``documentation``) is pure/side-effect-free with
respect to anything outside LangGraph's own checkpointed state:

  * ``intake_node`` performs exactly one read-only primary-key lookup and
    writes nothing.
  * ``records_retrieval`` is a read-only PostgreSQL retrieval (Phase 4);
    it writes nothing outside the returned state update.
  * The remaining pre-interrupt agent nodes call application services and
    write nothing outside the returned state update (Phase 6 LLM agents
    are generation-only; ClinicalDocument persistence happens in
    ``WorkflowOrchestrationService.resume_workflow`` after doctor approval).

This makes re-execution on resume (LangGraph re-runs the interrupted node
from its start when resuming) provably safe rather than "safe by
accident".
"""

from __future__ import annotations

import uuid
from typing import Any, Protocol

from langgraph.types import interrupt

from app.core.logging import get_logger
from app.core.observability import observed, record_operation, trace_scope
from app.db.graph_session import open_graph_session
from app.models.intake_record import IntakeRecord
from app.orchestration.contracts import (
    DocumentationService,
    KnowledgeRetrievalService,
    RecordsRetrievalService,
    WorkflowActionService,
)
from app.orchestration.preparation import is_prepared
from app.orchestration.state import (
    HumanReviewRequest,
    ReviewDecision,
    WorkflowStage,
    WorkflowState,
)

logger = get_logger(__name__)


class _Node(Protocol):
    """A graph node: reads the workflow state, returns the keys it updates."""

    def __call__(self, state: WorkflowState) -> dict[str, Any]: ...


_INTAKE_NOT_FOUND_ERROR = "intake_record_not_found"


@observed("node.intake")
def intake_node(state: WorkflowState) -> dict[str, Any]:
    """Validate that the intake record referenced at workflow-start time
    still exists and belongs to the expected encounter.

    Read-only and idempotent: opens its own short-lived SQLAlchemy session
    (the compiled graph is process-scoped infrastructure — Section 36 —
    and cannot close over a single request-scoped ``Session``) and
    performs one lookup by primary key. It does NOT use an LLM and does
    NOT perform any clinical interpretation (Section 12.1) — the only
    check is "does this row still exist and match this encounter".
    """

    intake_id = uuid.UUID(state["intake_id"])
    with open_graph_session() as session:
        record = session.get(IntakeRecord, intake_id)

    if record is None or str(record.encounter_id) != state["encounter_id"]:
        logger.warning(
            "Workflow intake validation failed (workflow_id=%s, intake_id=%s)",
            state["workflow_id"],
            state["intake_id"],
        )
        return {"current_stage": WorkflowStage.INTAKE.value, "error": _INTAKE_NOT_FOUND_ERROR}

    return {"current_stage": WorkflowStage.RECORDS_RETRIEVAL.value}


def route_after_intake(state: WorkflowState) -> str:
    """Conditional edge: an intake validation failure ends the workflow
    immediately rather than proceeding through the rest of the pipeline
    with an inconsistent state (spec Section 27: "a failed node should not
    silently produce fake successful output")."""

    return "failed" if state.get("error") else "ok"


def build_records_retrieval_node(service: RecordsRetrievalService) -> _Node:
    """Factory for the Records Retrieval node (Phase 4 — real PostgreSQL)."""

    @observed("node.records")
    def _node(state: WorkflowState) -> dict[str, Any]:
        # Prepared before the transaction opened (AUD-026): do not redo it.
        result = (
            state["records_context"]
            if is_prepared(state, "records_context")
            else (service.retrieve(state))
        )
        return {
            "records_context": result,
            "current_stage": WorkflowStage.KNOWLEDGE_RETRIEVAL.value,
        }

    return _node


def build_knowledge_retrieval_node(service: KnowledgeRetrievalService) -> _Node:
    """Factory for the Knowledge Retrieval node (Phase 6 — LLM + Hybrid RAG)."""

    @observed("node.knowledge")
    def _node(state: WorkflowState) -> dict[str, Any]:
        # Prepared before the transaction opened (AUD-026): no second model call.
        result = (
            state["knowledge_context"]
            if is_prepared(state, "knowledge_context")
            else service.retrieve(state)
        )
        return {"knowledge_context": result, "current_stage": WorkflowStage.DOCUMENTATION.value}

    return _node


def build_documentation_node(service: DocumentationService) -> _Node:
    """Factory for the Documentation node (Phase 6 — LLM structured draft).

    This node never touches the ``clinical_documents`` table. Persistence
    happens only when the assigned doctor approves, in
    ``WorkflowOrchestrationService.resume_workflow``.
    """

    @observed("node.documentation")
    def _node(state: WorkflowState) -> dict[str, Any]:
        # Prepared before the transaction opened (AUD-026): no second model call.
        result = (
            state["documentation_context"]
            if is_prepared(state, "documentation_context")
            else service.generate(state)
        )
        return {
            "documentation_context": result,
            "current_stage": WorkflowStage.HUMAN_REVIEW.value,
        }

    return _node


def human_review_node(state: WorkflowState) -> dict[str, Any]:
    """Pause the graph for human review via a genuine LangGraph interrupt
    (spec Section 12.5 — the most important part of Phase 3).

    IMPORTANT: everything before ``interrupt()`` in this node re-runs on
    resume, so it must be side-effect-free and idempotent — here it is a
    pure dict construction, no writes. The interrupt payload is a plain
    JSON-serializable dict containing only identifiers and a
    human-readable message, never an ORM object or unnecessary clinical
    data (Section 12.5).
    """

    request = HumanReviewRequest(
        type="human_review_required",
        workflow_id=state["workflow_id"],
        encounter_id=state["encounter_id"],
        clinical_document_id=state.get("clinical_document_id"),
        message="Review required before workflow can continue.",
    )
    decision_value = interrupt(request)
    decision = ReviewDecision(decision_value)
    with trace_scope(correlation_id=state.get("correlation_id"), workflow_id=state["workflow_id"]):
        record_operation("human.review", decision.value, "none", 0.0)

    if decision is ReviewDecision.REJECT:
        return {
            "human_review_decision": decision.value,
            "current_stage": WorkflowStage.REJECTED.value,
        }

    return {
        "human_review_decision": decision.value,
        "current_stage": WorkflowStage.WORKFLOW_ACTION.value,
    }


def route_after_human_review(state: WorkflowState) -> str:
    """Conditional edge (spec Section 14): REJECT terminates the graph;
    APPROVE continues to the mocked Workflow Action node. Phase 3 never
    silently finalizes a Phase 2 ``ClinicalDocument`` here — that remains
    governed exclusively by ``ClinicalDocumentService``."""

    if state.get("current_stage") == WorkflowStage.REJECTED.value:
        return "rejected"
    return "approved"


def build_workflow_action_node(service: WorkflowActionService) -> _Node:
    """Factory for the Workflow Action node.

    In production this is ``ApprovalCompletionService`` (AUD-037): approval
    completes the workflow and no action runs automatically. Real actions are
    chosen by the clinician and executed by the Workflow Action API.
    """

    @observed("node.action")
    def _node(state: WorkflowState) -> dict[str, Any]:
        result = service.execute(state)
        return {"workflow_action_result": result, "current_stage": WorkflowStage.COMPLETED.value}

    return _node
