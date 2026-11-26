"""Hybrid retrieval: semantic + BM25 -> RRF -> optional rerank -> top-K.

Both backends always contribute for ``strategy="hybrid"``. If either is
unavailable the request fails loudly (confirmed Phase 5 decision). Empty
result sets are returned explicitly with ``evidence_found=False``.

Stage 3: each request reads the active knowledge generation exactly once and
queries that same generation in both indexes, so a publish that happens
mid-request can never mix two snapshots. With no active generation the request
fails with ``KnowledgeNotInitializedError``.
"""

from __future__ import annotations

import time
import uuid
from typing import Any

from app.core.exceptions import KnowledgeBackendUnavailableError, KnowledgeNotInitializedError
from app.core.logging import get_logger
from app.core.observability import observed
from app.rag.contracts import RerankerClient
from app.rag.fusion import reciprocal_rank_fusion
from app.rag.generations import ActiveGenerationReader
from app.rag.models import (
    DocumentChunk,
    RankedPassage,
    RetrievalFilters,
    RetrievalMetadata,
    RetrievalResult,
    RetrievalStrategy,
)
from app.rag.query import normalize_query, validate_candidate_k, validate_top_k
from app.rag.retrievers import LexicalRetriever, SemanticRetriever

logger = get_logger(__name__)

MAX_TOP_K = 20
MAX_CANDIDATE_K = 50

FusedRow = tuple[DocumentChunk, float, dict[str, Any]]


class HybridRetriever:
    def __init__(
        self,
        semantic: SemanticRetriever,
        lexical: LexicalRetriever,
        *,
        generations: ActiveGenerationReader,
        embedding_model: str,
        embedding_dimension: int,
        rrf_k: int,
        query_max_length: int,
        reranker: RerankerClient | None = None,
        rerank_candidates: int = 20,
        reranker_model: str | None = None,
    ) -> None:
        self._semantic = semantic
        self._lexical = lexical
        self._generations = generations
        self._embedding_model = embedding_model
        self._embedding_dimension = embedding_dimension
        self._rrf_k = rrf_k
        self._query_max_length = query_max_length
        self._reranker = reranker
        self._rerank_candidates = rerank_candidates
        self._reranker_model = reranker_model

    def retrieve(
        self,
        raw_query: str,
        *,
        top_k: int,
        filters: RetrievalFilters | None = None,
        strategy: RetrievalStrategy = "hybrid",
        candidate_k: int | None = None,
        retrieval_request_id: str | None = None,
        rerank: bool = True,
    ) -> RetrievalResult:
        started = time.perf_counter()
        query = normalize_query(raw_query, max_length=self._query_max_length)
        top_k = validate_top_k(top_k, maximum=MAX_TOP_K)
        per_backend_k = validate_candidate_k(
            candidate_k if candidate_k is not None else max(top_k, 10),
            maximum=MAX_CANDIDATE_K,
        )
        applied_filters = filters or RetrievalFilters()
        request_id = retrieval_request_id or str(uuid.uuid4())
        try:
            active = self._generations.active()
        except Exception as exc:
            raise KnowledgeBackendUnavailableError(
                "The knowledge publication record is unavailable."
            ) from exc
        if active is None:
            raise KnowledgeNotInitializedError(
                "No knowledge generation has been published; run knowledge ingestion."
            )
        generation_id = active.id

        semantic_hits = []
        lexical_hits = []
        if strategy in {"hybrid", "semantic"}:
            semantic_hits = self._semantic.retrieve(
                query, top_k=per_backend_k, filters=applied_filters, generation_id=generation_id
            )
        if strategy in {"hybrid", "lexical"}:
            lexical_hits = self._lexical.retrieve(
                query, top_k=per_backend_k, filters=applied_filters, generation_id=generation_id
            )

        fused = _fuse(strategy, semantic_hits, lexical_hits, rrf_k=self._rrf_k)
        reranked = False
        if rerank and self._reranker is not None and fused and strategy == "hybrid":
            fused = _apply_rerank(
                self._reranker,
                query,
                fused,
                candidate_count=self._rerank_candidates,
            )
            reranked = True

        final_rows = fused[:top_k]
        passages = tuple(
            _to_passage(chunk, fusion_score, extras, rank=rank)
            for rank, (chunk, fusion_score, extras) in enumerate(final_rows, start=1)
        )
        latency_ms = (time.perf_counter() - started) * 1000
        metadata = RetrievalMetadata(
            query=query,
            strategy=strategy,
            top_k=top_k,
            candidate_k=per_backend_k,
            semantic_candidate_count=len(semantic_hits),
            lexical_candidate_count=len(lexical_hits),
            fused_candidate_count=len(fused),
            reranked=reranked,
            final_result_count=len(passages),
            evidence_found=bool(passages),
            embedding_model=self._embedding_model,
            embedding_dimension=self._embedding_dimension,
            reranker_model=self._reranker_model if reranked else None,
            rrf_k=self._rrf_k,
            retrieval_request_id=request_id,
            latency_ms=latency_ms,
        )
        logger.info(
            "Knowledge retrieval completed (retrieval_request_id=%s, strategy=%s, "
            "query_length=%s, top_k=%s, semantic_candidate_count=%s, "
            "lexical_candidate_count=%s, fused_candidate_count=%s, "
            "final_result_count=%s, latency_ms=%.1f, degraded_backend=false)",
            request_id,
            strategy,
            len(query),
            top_k,
            len(semantic_hits),
            len(lexical_hits),
            len(fused),
            len(passages),
            latency_ms,
        )
        return RetrievalResult(
            query=query,
            results=passages,
            retrieval_metadata=metadata,
            knowledge_generation_id=generation_id,
        )


def _fuse(
    strategy: RetrievalStrategy, semantic_hits, lexical_hits, *, rrf_k: int
) -> list[FusedRow]:
    if strategy == "semantic":
        return [
            (
                hit.chunk,
                float(hit.score),
                {
                    "semantic_score": hit.score,
                    "lexical_score": None,
                    "semantic_rank": hit.rank,
                    "lexical_rank": None,
                },
            )
            for hit in semantic_hits
        ]
    if strategy == "lexical":
        return [
            (
                hit.chunk,
                float(hit.score),
                {
                    "semantic_score": None,
                    "lexical_score": hit.score,
                    "semantic_rank": None,
                    "lexical_rank": hit.rank,
                },
            )
            for hit in lexical_hits
        ]
    return reciprocal_rank_fusion([semantic_hits, lexical_hits], rrf_k=rrf_k)


@observed("retrieval.rerank")
def _apply_rerank(
    reranker: RerankerClient,
    query: str,
    fused: list[FusedRow],
    *,
    candidate_count: int,
) -> list[FusedRow]:
    pool = fused[:candidate_count]
    remainder = fused[candidate_count:]
    texts = [chunk.text for chunk, _, _ in pool]
    ranked = reranker.rerank(query, texts, top_n=len(texts))
    score_by_index = dict(ranked)
    rescored: list[tuple[DocumentChunk, float, dict[str, Any], float]] = []
    for index, (chunk, fusion_score, extras) in enumerate(pool):
        updated = dict(extras)
        score = score_by_index.get(index)
        updated["rerank_score"] = score
        sort_key = score if score is not None else float("-inf")
        rescored.append((chunk, fusion_score, updated, sort_key))
    rescored.sort(key=lambda item: (-item[3], item[0].document_id, item[0].chunk_id))
    ordered = [(chunk, fusion_score, extras) for chunk, fusion_score, extras, _ in rescored]
    return ordered + remainder


def _to_passage(
    chunk: DocumentChunk, fusion_score: float, extras: dict[str, Any], *, rank: int
) -> RankedPassage:
    return RankedPassage(
        chunk_id=chunk.chunk_id,
        document_id=chunk.document_id,
        title=chunk.title,
        text=chunk.text,
        section=chunk.section,
        source=chunk.source,
        version=chunk.version,
        effective_date=chunk.effective_date,
        document_type=chunk.document_type,
        category=chunk.category,
        department=chunk.department,
        tags=chunk.tags,
        source_reference=chunk.source_reference,
        semantic_score=_maybe_float(extras.get("semantic_score")),
        lexical_score=_maybe_float(extras.get("lexical_score")),
        semantic_rank=_maybe_int(extras.get("semantic_rank")),
        lexical_rank=_maybe_int(extras.get("lexical_rank")),
        fusion_score=float(fusion_score),
        rerank_score=_maybe_float(extras.get("rerank_score")),
        final_rank=rank,
    )


def _maybe_float(value: object) -> float | None:
    if value is None:
        return None
    return float(value)


def _maybe_int(value: object) -> int | None:
    if value is None:
        return None
    return int(value)


def fail_if_backend_unhealthy(semantic_ok: bool, lexical_ok: bool) -> None:
    if semantic_ok and lexical_ok:
        return
    if not semantic_ok and not lexical_ok:
        raise KnowledgeBackendUnavailableError("Qdrant and Elasticsearch are unavailable.")
    if not semantic_ok:
        raise KnowledgeBackendUnavailableError("Qdrant is unavailable.")
    raise KnowledgeBackendUnavailableError("Elasticsearch is unavailable.")
