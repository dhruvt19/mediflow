"""Reproducible retrieval metrics: Precision@K, Recall@K, MRR@K."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class QueryMetrics:
    query_id: str
    precision_at_k: float
    recall_at_k: float
    mrr_at_k: float
    retrieved_ids: tuple[str, ...]
    relevant_ids: tuple[str, ...]
    hits: tuple[str, ...]
    misses: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class StrategyMetrics:
    strategy: str
    k: int
    precision_at_k: float
    recall_at_k: float
    mrr_at_k: float
    queries: tuple[QueryMetrics, ...]


def precision_at_k(retrieved: Iterable[str], relevant: set[str], k: int) -> float:
    ranked = list(retrieved)[:k]
    if not ranked:
        return 0.0
    hits = sum(1 for item in ranked if item in relevant)
    return hits / len(ranked)


def recall_at_k(retrieved: Iterable[str], relevant: set[str], k: int) -> float:
    if not relevant:
        return 0.0
    ranked = list(retrieved)[:k]
    hits = sum(1 for item in ranked if item in relevant)
    return hits / len(relevant)


def mrr_at_k(retrieved: Iterable[str], relevant: set[str], k: int) -> float:
    for rank, item in enumerate(list(retrieved)[:k], start=1):
        if item in relevant:
            return 1.0 / rank
    return 0.0


def evaluate_ranked_lists(
    *,
    strategy: str,
    k: int,
    rows: list[tuple[str, list[str], set[str]]],
) -> StrategyMetrics:
    """rows: (query_id, retrieved_chunk_ids, relevant_chunk_ids)."""

    per_query: list[QueryMetrics] = []
    for query_id, retrieved, relevant in rows:
        ranked = retrieved[:k]
        hits = tuple(item for item in ranked if item in relevant)
        misses = tuple(sorted(relevant - set(ranked)))
        per_query.append(
            QueryMetrics(
                query_id=query_id,
                precision_at_k=precision_at_k(ranked, relevant, k),
                recall_at_k=recall_at_k(ranked, relevant, k),
                mrr_at_k=mrr_at_k(ranked, relevant, k),
                retrieved_ids=tuple(ranked),
                relevant_ids=tuple(sorted(relevant)),
                hits=hits,
                misses=misses,
            )
        )
    count = len(per_query) or 1
    return StrategyMetrics(
        strategy=strategy,
        k=k,
        precision_at_k=sum(item.precision_at_k for item in per_query) / count,
        recall_at_k=sum(item.recall_at_k for item in per_query) / count,
        mrr_at_k=sum(item.mrr_at_k for item in per_query) / count,
        queries=tuple(per_query),
    )


@dataclass(frozen=True, slots=True)
class NegativeQueryResult:
    """One query no corpus passage answers, and what retrieval returned for it."""

    query_id: str
    kind: str
    retrieved_ids: tuple[str, ...]
    top_rerank_score: float | None

    @property
    def false_evidence(self) -> bool:
        return bool(self.retrieved_ids)


@dataclass(frozen=True, slots=True)
class NegativeQueryMetrics:
    """Negative retrieval (AUD-023): reporting evidence for these is always wrong."""

    strategy: str
    min_rerank_score: float | None
    results: tuple[NegativeQueryResult, ...]

    @property
    def false_evidence_rate(self) -> float:
        if not self.results:
            return 0.0
        return sum(1 for item in self.results if item.false_evidence) / len(self.results)

    @property
    def offenders(self) -> tuple[str, ...]:
        return tuple(item.query_id for item in self.results if item.false_evidence)

    def as_dict(self) -> dict[str, object]:
        return {
            "strategy": self.strategy,
            "min_rerank_score": self.min_rerank_score,
            "query_count": len(self.results),
            "false_evidence_rate": self.false_evidence_rate,
            "offenders": list(self.offenders),
            "queries": [
                {
                    "query_id": item.query_id,
                    "kind": item.kind,
                    "false_evidence": item.false_evidence,
                    "retrieved_ids": list(item.retrieved_ids),
                    "top_rerank_score": item.top_rerank_score,
                }
                for item in self.results
            ],
        }
