"""Deterministic, side-effect-free mock implementations of the Phase 3
agent contracts (spec Section 12).

NON-NEGOTIABLE SCOPE BOUNDARY (spec Section 2): none of these classes call
an LLM, perform embeddings/vector/BM25 retrieval, or touch any external
system. Every result is a hardcoded, clearly-labeled placeholder
(``mock: True``) — see ``app.orchestration.contracts`` for the seam these
establish for later phases.
"""

from __future__ import annotations

from datetime import UTC, datetime

from app.orchestration.state import (
    DocumentationResult,
    KnowledgeRetrievalResult,
    RecordsRetrievalResult,
    WorkflowActionResult,
    WorkflowState,
)


class MockRecordsRetrievalService:
    """Phase 3 stand-in retained for isolated Protocol tests.

    Production ``GraphFactory`` now defaults to
    ``RealRecordsRetrievalService``. This mock still implements the same
    ``RecordsRetrievalResult`` shape (``mock: True``, empty contexts) and
    does not read the database.
    """

    def retrieve(self, state: WorkflowState) -> RecordsRetrievalResult:
        encounter_id = state["encounter_id"]
        return RecordsRetrievalResult(
            mock=True,
            summary=f"mocked_records_context for encounter {encounter_id}",
            source="phase3_mock_records_retrieval",
            retrieved_at=datetime.now(UTC).isoformat(),
            patient_context=None,
            encounter_context=None,
            intake_context=None,
            clinical_documents=[],
            appointments=[],
            source_metadata=[],
        )


class MockKnowledgeRetrievalService:
    """Phase 3 stand-in for the future Knowledge Retrieval Agent. Hybrid
    RAG / Qdrant / Elasticsearch / embeddings / reranking are explicitly
    Phase 5/6 concerns — none of that exists here."""

    def retrieve(self, state: WorkflowState) -> KnowledgeRetrievalResult:
        return KnowledgeRetrievalResult(
            mock=True,
            summary="mocked_knowledge_context",
            source="phase3_mock_knowledge_retrieval",
            query="",
            evidence_found=False,
            passages=[],
            retrieval_request_id=None,
            prompt_version=None,
        )


class MockDocumentationService:
    """Phase 3 stand-in for the future Documentation Agent. LLM-based
    drafting/grounding/citations are explicitly Phase 6 concerns.

    Confirmed Phase 3 design decision (spec Section 52.1, Option A):
    produces a mock payload only, entirely inside LangGraph state. It does
    NOT read or write any ``ClinicalDocument`` row — clinical document
    finalization remains governed exclusively by Phase 2's
    ``ClinicalDocumentService`` state machine.
    """

    def generate(self, state: WorkflowState) -> DocumentationResult:
        return DocumentationResult(
            mock=True,
            content="MOCK DOCUMENTATION OUTPUT — PHASE 3",
            document_type="soap_note",
            sections=[],
            missing_information=[],
            document_insufficient=True,
            claimed_facts=[],
            prompt_version=None,
            llm_model=None,
            generation_attempt=0,
        )


class MockWorkflowActionService:
    """Phase 3 stand-in for the future Workflow Action Agent. Real
    external actions (appointments, messages, MCP-mediated calls) are
    explicitly a Phase 8 concern — this mock never calls an external
    system, never creates a real appointment, and never sends a message.
    """

    def execute(self, state: WorkflowState) -> WorkflowActionResult:
        return WorkflowActionResult(
            mock=True,
            action_taken="none",
            summary="mocked_workflow_action — no real external action was executed",
        )
