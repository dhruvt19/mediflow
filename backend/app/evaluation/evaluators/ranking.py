"""Ranked-list sources for retrieval evaluation."""

from __future__ import annotations

from typing import Protocol

from app.evaluation.datasets.models import EvaluationCase
from app.evaluation.errors import EvaluationError
from app.evaluation.metrics.retrieval import RETRIEVAL_STRATEGIES
from app.rag.filters import filters_from_mapping
from app.rag.hybrid import HybridRetriever
from app.rag.models import RetrievalStrategy


class RankingSource(Protocol):
    """Supplies per-strategy chunk id lists for one retrieval case."""

    name: str

    def rankings_for(self, case: EvaluationCase, *, k: int) -> dict[str, list[str]]: ...


class CapturedRankingSource:
    """Uses rankings stored on the case. No index calls."""

    name = "captured_fixture"

    def rankings_for(self, case: EvaluationCase, *, k: int) -> dict[str, list[str]]:
        _ = k
        rankings = case.input.get("strategy_rankings")
        if not isinstance(rankings, dict):
            raise EvaluationError(f"{case.case_id} has no captured rankings.")
        return {strategy: list(rankings.get(strategy) or []) for strategy in RETRIEVAL_STRATEGIES}


class RetrieverRankingSource:
    """Scores lexical, semantic, hybrid, and reranked hybrid through Phase 5."""

    def __init__(
        self, retriever: HybridRetriever, *, source_name: str = "phase5_retriever"
    ) -> None:
        self._retriever = retriever
        self.name = source_name

    def rankings_for(self, case: EvaluationCase, *, k: int) -> dict[str, list[str]]:
        query = str(case.input.get("query") or "")
        filters = filters_from_mapping(case.input.get("metadata_filters") or {})
        ranked: dict[str, list[str]] = {}
        for label, strategy, rerank in (
            ("lexical", "lexical", False),
            ("semantic", "semantic", False),
            ("hybrid", "hybrid", False),
            ("hybrid_rerank", "hybrid", True),
        ):
            result = self._retriever.retrieve(
                query,
                top_k=k,
                filters=filters,
                strategy=_as_strategy(strategy),
                rerank=rerank,
            )
            ranked[label] = [passage.chunk_id for passage in result.results]
        return ranked


def _as_strategy(value: str) -> RetrievalStrategy:
    if value not in {"semantic", "lexical", "hybrid"}:
        raise EvaluationError(f"Unknown retrieval strategy: {value}")
    return value  # type: ignore[return-value]
