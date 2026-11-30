"""Application service for knowledge retrieval (retrieval-only).

Not connected to LangGraph. No LLM. No patient records. No dedicated
audit event: this path reads synthetic hospital knowledge, not PHI, and
Phase 4 already established that high-volume retrieval is logged rather
than written to ``audit_events``.
"""

from __future__ import annotations

from typing import Protocol

from app.rag.filters import filters_from_mapping
from app.rag.models import BackendHealth, RetrievalResult, RetrievalStrategy
from app.rag.runtime import RagRuntime


class KnowledgeSearchService(Protocol):
    """Retrieval port consumed by the query agent and observable service decorators."""

    def retrieve(
        self, query: str, *, top_k: int, candidate_k: int | None = None
    ) -> RetrievalResult:
        """Return actual backend evidence for the generated query."""
        ...


class KnowledgeRetrievalApplicationService:
    def __init__(self, runtime: RagRuntime) -> None:
        self._runtime = runtime

    def retrieve(
        self,
        query: str,
        *,
        top_k: int,
        filters: dict[str, object] | None = None,
        strategy: RetrievalStrategy = "hybrid",
        candidate_k: int | None = None,
    ) -> RetrievalResult:
        return self._runtime.retrieve(
            query,
            top_k=top_k,
            filters=filters_from_mapping(filters),
            strategy=strategy,
            candidate_k=candidate_k,
        )

    def health(self) -> tuple[BackendHealth, BackendHealth]:
        return self._runtime.health()
