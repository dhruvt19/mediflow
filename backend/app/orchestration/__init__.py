"""Phase 3 — LangGraph orchestration layer.

This package contains the durable workflow orchestration skeleton that
sits between the FastAPI API layer and Phase 2's domain services:

    API -> WorkflowOrchestrationService -> GraphRuntime (this package)
                                              -> GraphFactory
                                              -> nodes (thin, mocked)
                                              -> Phase 2 services/repositories

IMPORTANT SCOPE BOUNDARY: every agent node in this package is a
deterministic mock (Section 2/12 of the Phase 3 spec). No LLM, RAG, vector
database, Elasticsearch, or external integration exists anywhere in this
package. See ``app/orchestration/mocks.py`` for the mocked agent
implementations and ``README.md`` ("Phase 3") for the full design writeup.
"""

from __future__ import annotations
