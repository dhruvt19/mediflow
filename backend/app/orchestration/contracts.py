"""Seam interfaces (spec Section 34) that mock services implement in
Phase 3 and real services will implement in later phases, without any
change to graph structure or node wiring:

    Phase 3:   RecordsRetrievalNode   -> MockRecordsRetrievalService
    Phase 4:   RecordsRetrievalNode   -> RealRecordsRetrievalService  (production default)

    Phase 3:   KnowledgeRetrievalNode -> MockKnowledgeRetrievalService
    Phase 6:   KnowledgeRetrievalNode -> KnowledgeRetrievalAgent

    Phase 3:   DocumentationNode      -> MockDocumentationService
    Phase 6:   DocumentationNode      -> DocumentationAgent (LLM)

    Phase 3:   WorkflowActionNode     -> MockWorkflowActionService
    Phase 8:   WorkflowActionNode stays that mock. Real execution is
               WorkflowActionService, called by an explicit API after
               doctor approval. The node does not call it. Not MCP.

These are intentionally narrow ``Protocol``s (structural typing, no
inheritance required) rather than a generic "agent framework" abstraction
— see spec Section 35 ("no unnecessary abstractions").
"""

from __future__ import annotations

from typing import Protocol

from app.orchestration.state import (
    DocumentationResult,
    KnowledgeRetrievalResult,
    RecordsRetrievalResult,
    WorkflowActionResult,
    WorkflowState,
)


class RecordsRetrievalService(Protocol):
    def retrieve(self, state: WorkflowState) -> RecordsRetrievalResult: ...


class KnowledgeRetrievalService(Protocol):
    def retrieve(self, state: WorkflowState) -> KnowledgeRetrievalResult: ...


class DocumentationService(Protocol):
    def generate(self, state: WorkflowState) -> DocumentationResult: ...


class WorkflowActionService(Protocol):
    def execute(self, state: WorkflowState) -> WorkflowActionResult: ...
