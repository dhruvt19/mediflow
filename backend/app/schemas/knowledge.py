"""Pydantic contracts for the Phase 5 knowledge retrieval API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.rag.hybrid import MAX_CANDIDATE_K, MAX_TOP_K
from app.rag.models import RankedPassage, RetrievalMetadata, RetrievalResult


class KnowledgeRetrieveRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    top_k: int = Field(default=5, ge=1, le=MAX_TOP_K)
    filters: dict[str, Any] | None = None
    strategy: Literal["hybrid", "semantic", "lexical"] = "hybrid"
    candidate_k: int | None = Field(default=None, ge=1, le=MAX_CANDIDATE_K)

    @field_validator("filters")
    @classmethod
    def _reject_raw_dsl(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        if value is None:
            return value
        banned = {"query", "bool", "must", "should", "knn", "vector", "filter", "dsl"}
        if banned.intersection(value):
            raise ValueError("Raw backend query DSL is not allowed.")
        return value


class RankedPassagePublic(BaseModel):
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
    tags: list[str]
    source_reference: str
    semantic_score: float | None
    lexical_score: float | None
    semantic_rank: int | None
    lexical_rank: int | None
    fusion_score: float
    rerank_score: float | None
    final_rank: int

    @classmethod
    def from_passage(cls, passage: RankedPassage) -> RankedPassagePublic:
        return cls(
            chunk_id=passage.chunk_id,
            document_id=passage.document_id,
            title=passage.title,
            text=passage.text,
            section=passage.section,
            source=passage.source,
            version=passage.version,
            effective_date=passage.effective_date,
            document_type=passage.document_type,
            category=passage.category,
            department=passage.department,
            tags=list(passage.tags),
            source_reference=passage.source_reference,
            semantic_score=passage.semantic_score,
            lexical_score=passage.lexical_score,
            semantic_rank=passage.semantic_rank,
            lexical_rank=passage.lexical_rank,
            fusion_score=passage.fusion_score,
            rerank_score=passage.rerank_score,
            final_rank=passage.final_rank,
        )


class RetrievalMetadataPublic(BaseModel):
    query: str
    strategy: str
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
    degraded: bool
    failed_backend: str | None
    min_rerank_score: float | None = None
    below_threshold_count: int = 0

    @classmethod
    def from_metadata(cls, metadata: RetrievalMetadata) -> RetrievalMetadataPublic:
        return cls(
            query=metadata.query,
            strategy=metadata.strategy,
            top_k=metadata.top_k,
            candidate_k=metadata.candidate_k,
            semantic_candidate_count=metadata.semantic_candidate_count,
            lexical_candidate_count=metadata.lexical_candidate_count,
            fused_candidate_count=metadata.fused_candidate_count,
            reranked=metadata.reranked,
            final_result_count=metadata.final_result_count,
            evidence_found=metadata.evidence_found,
            embedding_model=metadata.embedding_model,
            embedding_dimension=metadata.embedding_dimension,
            reranker_model=metadata.reranker_model,
            rrf_k=metadata.rrf_k,
            retrieval_request_id=metadata.retrieval_request_id,
            latency_ms=metadata.latency_ms,
            degraded=metadata.degraded,
            failed_backend=metadata.failed_backend,
            min_rerank_score=metadata.min_rerank_score,
            below_threshold_count=metadata.below_threshold_count,
        )


class KnowledgeRetrieveResponse(BaseModel):
    query: str
    results: list[RankedPassagePublic]
    retrieval_metadata: RetrievalMetadataPublic

    @classmethod
    def from_result(cls, result: RetrievalResult) -> KnowledgeRetrieveResponse:
        return cls(
            query=result.query,
            results=[RankedPassagePublic.from_passage(item) for item in result.results],
            retrieval_metadata=RetrievalMetadataPublic.from_metadata(result.retrieval_metadata),
        )


class KnowledgeBackendHealthPublic(BaseModel):
    name: str
    reachable: bool
    configured: bool
    initialized: bool
    detail: str


class KnowledgeHealthResponse(BaseModel):
    status: str
    backends: list[KnowledgeBackendHealthPublic]
