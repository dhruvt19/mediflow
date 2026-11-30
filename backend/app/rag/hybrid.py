"""Hybrid retrieval: semantic + BM25 -> RRF -> optional rerank -> top-K.

Both backends always contribute for ``strategy="hybrid"``. If either is
unavailable the request fails loudly (confirmed Phase 5 decision). Empty
result sets are returned explicitly with ``evidence_found=False``.
"""

from __future__ import annotations

import dataclasses
import threading
import time
import uuid
from collections.abc import Callable
from typing import Any

from app.core.exceptions import KnowledgeBackendUnavailableError
from app.core.logging import get_logger
from app.core.observability import observed
from app.rag.contracts import RerankerClient
from app.rag.errors import KnowledgeEmbeddingModelMismatchError
from app.rag.fusion import reciprocal_rank_fusion
from app.rag.models import (
    ActiveGeneration,
    DocumentChunk,
    RankedPassage,
    RetrievalFilters,
    RetrievalMetadata,
    RetrievalResult,
    RetrievalStrategy,
    RetrievedCandidate,
)
from app.rag.query import normalize_query, validate_candidate_k, validate_top_k
from app.rag.retrievers import LexicalRetriever, SemanticRetriever

logger = get_logger(__name__)

MAX_TOP_K = 20
MAX_CANDIDATE_K = 50

FusedRow = tuple[DocumentChunk, float, dict[str, Any]]

#: Reports the live generation with its embedding identity (AUD-021, AUD-051).
GenerationSource = Callable[[], ActiveGeneration | None]


class HybridRetriever:
    def __init__(
        self,
        semantic: SemanticRetriever,
        lexical: LexicalRetriever,
        *,
        embedding_model: str,
        embedding_dimension: int,
        rrf_k: int,
        query_max_length: int,
        reranker: RerankerClient | None = None,
        rerank_candidates: int = 20,
        reranker_model: str | None = None,
        min_rerank_score: float | None = None,
    ) -> None:
        self._semantic = semantic
        self._lexical = lexical
        self._embedding_model = embedding_model
        self._embedding_dimension = embedding_dimension
        self._rrf_k = rrf_k
        self._query_max_length = query_max_length
        self._reranker = reranker
        self._rerank_candidates = rerank_candidates
        self._reranker_model = reranker_model
        self._min_rerank_score = min_rerank_score
        #: The live ingestion generation (AUD-021); ``None`` = no filtering.
        self._active_generation: GenerationSource | None = None
        #: Legacy generations (no recorded model) already warned about, once each.
        self._unverified_warned: set[str] = set()
        self._warn_lock = threading.Lock()

    def follow_generation(self, source: GenerationSource) -> None:
        """Retrieve only from the generation ``source`` reports as live (AUD-021).

        Before each retrieval the live generation's recorded embedding model is
        checked against the model that embeds queries (AUD-051, AI-21).
        """

        self._active_generation = source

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
        live = self._active_generation() if self._active_generation else None
        if live is not None:
            self._require_compatible(live)
            # Only the live generation is ever retrieved (AUD-021): retired or
            # half-built generations stay invisible until deleted.
            applied_filters = dataclasses.replace(applied_filters, index_generation=live.generation)
        request_id = retrieval_request_id or str(uuid.uuid4())

        semantic_hits = []
        lexical_hits = []
        if strategy in {"hybrid", "semantic"}:
            semantic_hits = self._semantic.retrieve(
                query, top_k=per_backend_k, filters=applied_filters
            )
        if strategy in {"hybrid", "lexical"}:
            lexical_hits = self._lexical.retrieve(
                query, top_k=per_backend_k, filters=applied_filters
            )

        fused = _fuse(strategy, semantic_hits, lexical_hits, rrf_k=self._rrf_k)
        reranked = False
        below_threshold = 0
        if rerank and self._reranker is not None and fused and strategy == "hybrid":
            fused = _apply_rerank(
                self._reranker,
                query,
                fused,
                candidate_count=self._rerank_candidates,
            )
            reranked = True
            if self._min_rerank_score is not None:
                # Relevance cut-off (AUD-003): fusion always returns *something*,
                # so without it an off-topic query still reported evidence.
                # Rows outside the rerank pool have no score and are not relevant.
                kept = [
                    row
                    for row in fused
                    if row[2].get("rerank_score") is not None
                    and row[2]["rerank_score"] >= self._min_rerank_score
                ]
                below_threshold = len(fused) - len(kept)
                fused = kept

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
            min_rerank_score=self._min_rerank_score if reranked else None,
            below_threshold_count=below_threshold,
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
        return RetrievalResult(query=query, results=passages, retrieval_metadata=metadata)

    def _require_compatible(self, live: ActiveGeneration) -> None:
        """Refuse a live generation written by another embedding model (AUD-051, AI-21).

        A different model maps text into a different vector space, so its
        neighbours would be wrong even when the dimension matches. Every
        strategy is refused, lexical included: the deployment is misconfigured
        until the corpus is re-ingested with the configured model. A legacy
        generation (no recorded model) is still served, with one warning.
        """

        model = self._semantic.embedding_model
        dimension = self._semantic.embedding_dimension
        if live.embedding_model is None:
            with self._warn_lock:
                first = live.generation not in self._unverified_warned
                self._unverified_warned.add(live.generation)
            if first:
                logger.warning(
                    "Live knowledge generation %s has no recorded embedding model; "
                    "serving it unverified until the next ingestion",
                    live.generation,
                    extra={"event": "rag.generation.model_unrecorded", "model": model},
                )
            return
        if live.embedding_model != model or (
            live.embedding_dimension is not None and live.embedding_dimension != dimension
        ):
            logger.error(
                "Live knowledge generation %s was embedded with %s (dim=%s); "
                "the configured query model is %s (dim=%s)",
                live.generation,
                live.embedding_model,
                live.embedding_dimension,
                model,
                dimension,
                extra={"event": "rag.generation.model_mismatch", "model": model},
            )
            raise KnowledgeEmbeddingModelMismatchError()


def _fuse(
    strategy: RetrievalStrategy,
    semantic_hits: list[RetrievedCandidate],
    lexical_hits: list[RetrievedCandidate],
    *,
    rrf_k: int,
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
        content_sha256=chunk.content_sha256,
        index_generation=chunk.index_generation,
    )


def _maybe_float(value: float | None) -> float | None:
    if value is None:
        return None
    return float(value)


def _maybe_int(value: int | None) -> int | None:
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
