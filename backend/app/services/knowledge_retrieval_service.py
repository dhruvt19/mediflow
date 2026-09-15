"""Application service for knowledge retrieval (retrieval-only).

Not connected to LangGraph. No LLM. No patient records. No dedicated
audit event: this path reads synthetic hospital knowledge, not PHI, and
Phase 4 already established that high-volume retrieval is logged rather
than written to ``audit_events``.
"""

from __future__ import annotations

from app.rag.filters import filters_from_mapping
from app.rag.models import RetrievalResult, RetrievalStrategy
from app.rag.runtime import RagRuntime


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

    def health(self):
        return self._runtime.health()
