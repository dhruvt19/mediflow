"""Typed documents, chunks, filters, and retrieval results for Phase 5.

SDK types from Qdrant and Elasticsearch must never appear here.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

RetrievalStrategy = Literal["semantic", "lexical", "hybrid"]


@dataclass(frozen=True, slots=True)
class SourceDocument:
    """A parsed synthetic hospital knowledge document."""

    document_id: str
    title: str
    source: str
    document_type: str
    version: str
    effective_date: str
    category: str
    department: str
    tags: tuple[str, ...]
    text: str
    relative_path: str


@dataclass(frozen=True, slots=True)
class DocumentChunk:
    """A provenance-preserving passage derived from a source document."""

    chunk_id: str
    document_id: str
    chunk_index: int
    text: str
    title: str
    section: str
    document_type: str
    category: str
    department: str
    version: str
    effective_date: str
    source: str
    tags: tuple[str, ...]
    source_reference: str


@dataclass(frozen=True, slots=True)
class RetrievalFilters:
    """Application-constructed metadata filters. Never a raw backend DSL."""

    category: str | None = None
    document_type: str | None = None
    version: str | None = None
    department: str | None = None
    tags: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class RetrievedCandidate:
    """A single backend hit before fusion/reranking."""

    chunk: DocumentChunk
    score: float
    rank: int
    backend: Literal["qdrant", "elasticsearch"]


@dataclass(frozen=True, slots=True)
class RankedPassage:
    """Citation-ready retrieved passage. Text is copied from the corpus."""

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
    tags: tuple[str, ...]
    source_reference: str
    semantic_score: float | None
    lexical_score: float | None
    semantic_rank: int | None
    lexical_rank: int | None
    fusion_score: float
    rerank_score: float | None
    final_rank: int


@dataclass(frozen=True, slots=True)
class RetrievalMetadata:
    query: str
    strategy: RetrievalStrategy
    top_k: int
    candidate_k: int
    semantic_candidate_count: int
    lexical_candidate_count: int
    fused_candidate_count: int
    reranked: bool
    final_result_count: int
    evidence_found: bool
    embedding_model: str
    embedding_dimension: int
    reranker_model: str | None
    rrf_k: int
    retrieval_request_id: str
    latency_ms: float
    degraded: bool = False
    failed_backend: str | None = None


@dataclass(frozen=True, slots=True)
class RetrievalResult:
    query: str
    results: tuple[RankedPassage, ...]
    retrieval_metadata: RetrievalMetadata
    #: Stage 3: the one knowledge generation both backends were queried in.
    knowledge_generation_id: str | None = None


@dataclass(frozen=True, slots=True)
class IngestionReport:
    """Outcome of indexing a corpus into both backends.

    Qdrant and Elasticsearch are not cross-system atomic. A partial
    failure must never be reported as success.
    """

    corpus_version: str
    document_count: int
    chunk_count: int
    qdrant_upserted: int
    elasticsearch_upserted: int
    qdrant_ok: bool
    elasticsearch_ok: bool
    partial_failure: bool
    errors: tuple[str, ...] = field(default_factory=tuple)
    #: Stage 3: ``published`` (new generation active), ``unchanged`` (identical
    #: snapshot already active, nothing written) or ``failed``.
    outcome: str = "failed"
    #: The generation this run staged or, for ``unchanged``, the active one.
    generation_id: str | None = None
    #: The generation that was active before this run, if any.
    previous_generation_id: str | None = None

    @property
    def success(self) -> bool:
        return (
            self.outcome in {"published", "unchanged"}
            and self.qdrant_ok
            and self.elasticsearch_ok
            and not self.partial_failure
        )


@dataclass(frozen=True, slots=True)
class BackendHealth:
    name: str
    reachable: bool
    configured: bool
    initialized: bool
    detail: str
