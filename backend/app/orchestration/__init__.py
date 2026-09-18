"""Phase 3 — LangGraph orchestration layer.

This package contains the durable workflow orchestration skeleton that
sits between the FastAPI API layer and Phase 2's domain services:

    API -> WorkflowOrchestrationService -> GraphRuntime (this package)
                                              -> GraphFactory
                                              -> nodes (thin, mocked)
                                              -> Phase 2 services/repositories

SCOPE BOUNDARY: ``records_retrieval`` is the real Phase 4 PostgreSQL
retrieval service. ``knowledge_retrieval`` and ``documentation`` are
Phase 6 LLM agents. ``workflow_action`` remains a deterministic mock.
"""

from __future__ import annotations
