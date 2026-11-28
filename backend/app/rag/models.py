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
class DocumentChunk:  # pylint: disable=too-many-instance-attributes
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
    #: SHA-256 of ``text`` (AUD-021): a citation records it, so a later reader
    #: can tell whether the cited passage is still the text that was cited.
    content_sha256: str = ""
    #: The ingestion generation this copy belongs to (AUD-021). Empty for
    #: chunks written before generations existed.
    index_generation: str = ""


@dataclass(frozen=True, slots=True)
class RetrievalFilters:
    """Application-constructed metadata filters. Never a raw backend DSL."""

    category: str | None = None
    document_type: str | None = None
    version: str | None = None
    department: str | None = None
    tags: tuple[str, ...] = ()
    #: Restrict results to one ingestion generation (AUD-021). Set by the
    #: application from the active generation, never by a caller.
    index_generation: str | None = None


@dataclass(frozen=True, slots=True)
class RetrievedCandidate:
    """A single backend hit before fusion/reranking."""

    chunk: DocumentChunk
    score: float
    rank: int
    backend: Literal["qdrant", "elasticsearch"]


@dataclass(frozen=True, slots=True)
class RankedPassage:  # pylint: disable=too-many-instance-attributes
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
    #: Provenance of the exact text (AUD-021), copied from the indexed chunk.
    content_sha256: str = ""
    index_generation: str = ""


@dataclass(frozen=True, slots=True)
class RetrievalMetadata:  # pylint: disable=too-many-instance-attributes
    # An immutable record of one retrieval's provenance; every field is reported.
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
    #: Relevance cut-off applied to cross-encoder scores (None when not reranked).
    min_rerank_score: float | None = None
    #: Candidates dropped because they scored below ``min_rerank_score``.
    below_threshold_count: int = 0


@dataclass(frozen=True, slots=True)
class RetrievalResult:
    query: str
    results: tuple[RankedPassage, ...]
    retrieval_metadata: RetrievalMetadata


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
    #: The generation this run wrote, and whether it became the active one.
    index_generation: str = ""
    activated: bool = False
    #: Chunks whose text differs from the active generation's chunk with the
    #: same id - i.e. a document edited without a version bump (AUD-021).
    changed_without_version: tuple[str, ...] = field(default_factory=tuple)
    #: Rows of older generations removed after the switch.
    retired_removed: int = 0

    @property
    def success(self) -> bool:
        return self.qdrant_ok and self.elasticsearch_ok and not self.partial_failure


@dataclass(frozen=True, slots=True)
class ActiveGeneration:
    """The live ingestion generation and the embedding model that wrote it (AUD-051).

    ``embedding_model`` and ``embedding_dimension`` are ``None`` for a legacy
    generation, built before the model was recorded.
    """

    generation: str
    embedding_model: str | None = None
    embedding_dimension: int | None = None


@dataclass(frozen=True, slots=True)
class BackendHealth:
    name: str
    reachable: bool
    configured: bool
    initialized: bool
    detail: str
