"""Reciprocal Rank Fusion (RRF) over heterogeneous retrievers.

Qdrant cosine similarity and Elasticsearch BM25 scores are not on a
shared scale, so ranks — not raw scores — are fused:

    RRF(d) = sum_i  1 / (k + rank_i(d))

where rank is 1-based. Isolated and deterministic.
"""

from __future__ import annotations

from collections import defaultdict

from app.rag.models import DocumentChunk, RetrievedCandidate


def reciprocal_rank_fusion(
    ranked_lists: list[list[RetrievedCandidate]],
    *,
    rrf_k: int,
) -> list[tuple[DocumentChunk, float, dict[str, float | int | None]]]:
    """Merge ranked candidate lists.

    Returns a list of
    ``(chunk, fusion_score, extras)`` sorted by fusion score descending,
    then ``document_id`` / ``chunk_id`` ascending for ties.
    ``extras`` holds per-backend ranks and raw scores.
    """

    if rrf_k < 1:
        raise ValueError("rrf_k must be >= 1")

    scores: dict[str, float] = defaultdict(float)
    chunks: dict[str, DocumentChunk] = {}
    extras: dict[str, dict[str, float | int | None]] = defaultdict(
        lambda: {
            "semantic_score": None,
            "lexical_score": None,
            "semantic_rank": None,
            "lexical_rank": None,
        }
    )

    for ranked in ranked_lists:
        for candidate in ranked:
            chunk_id = candidate.chunk.chunk_id
            chunks[chunk_id] = candidate.chunk
            scores[chunk_id] += 1.0 / (rrf_k + candidate.rank)
            slot = extras[chunk_id]
            if candidate.backend == "qdrant":
                slot["semantic_score"] = candidate.score
                slot["semantic_rank"] = candidate.rank
            elif candidate.backend == "elasticsearch":
                slot["lexical_score"] = candidate.score
                slot["lexical_rank"] = candidate.rank

    merged = [(chunks[chunk_id], scores[chunk_id], dict(extras[chunk_id])) for chunk_id in scores]
    merged.sort(
        key=lambda item: (-item[1], item[0].document_id, item[0].chunk_id),
    )
    return merged
