"""Retrieval evaluation over captured or live rankings.

Each strategy is scored separately on its own query cohort. Retrieval success
(``recall_at_k``, ``hit``) is measured independently of ranking quality
(``mrr_at_k``, ``ndcg_at_k``, ``top1_relevant_rate``); ranking quality is
**unconditional**, so a query that completely missed its evidence scores ``0``
and is never dropped for having zero recall. Where a ranking question is only
meaningful for queries that retrieved something, that metric is named after its
condition (``..._given_complete_recall``) and its cohort is explicit.

Per-query observations are retained in the emitted rows so paired
cross-strategy analysis stays possible. Evaluation errors are not retrieval
failures: a source that raises propagates rather than being recorded as a miss.
"""

from __future__ import annotations

from app.evaluation.checks import outcome
from app.evaluation.datasets.models import EvaluationCase
from app.evaluation.evaluators.ranking import RankingSource
from app.evaluation.metrics.retrieval import (
    RETRIEVAL_STRATEGIES,
    RetrievalObservation,
    observe_query,
    top1_relevant,
    unlabelled_retrieved_ids,
)
from app.evaluation.models import CheckOutcome
from app.evaluation.routing import group_applicable
from app.evaluation.taxonomy import FailureCategory


class RetrievalEvaluator:
    """Scores BM25, dense, hybrid RRF and reranked hybrid separately."""

    name = "retrieval"

    def __init__(self, source: RankingSource) -> None:
        self._source = source

    def supports(self, case: EvaluationCase) -> bool:
        """Retrieval labels route here regardless of tags."""

        return group_applicable("retrieval", case)

    def evaluate(self, case: EvaluationCase, *, k: int) -> list[CheckOutcome]:
        relevant = {str(item) for item in case.expected.get("evidence_ids") or []}
        rankings = self._source.rankings_for(case, k=k)
        outcomes: list[CheckOutcome] = []
        for strategy in RETRIEVAL_STRATEGIES:
            observation = observe_query(
                case.case_id,
                strategy,
                list(rankings.get(strategy) or []),
                relevant,
                k,
            )
            outcomes.extend(_observation_outcomes(observation, rankings, relevant, k))
        return outcomes


def _observation_outcomes(
    observation: RetrievalObservation,
    rankings: dict[str, list[str]],
    relevant: set[str],
    k: int,
) -> list[CheckOutcome]:
    """Turn one query/strategy observation into typed rows.

    Rows are emitted only for **applicable** queries (those with at least one
    relevance label), so a query with no ground truth contributes nothing to any
    denominator instead of contributing a vacuous perfect score. Each metric is
    emitted exactly once per query: a failure is attached to its own row rather
    than producing a second row that would be aggregated twice.
    """

    if not observation.applicable:
        return []
    strategy = observation.strategy
    refs = _evidence_refs(observation)
    stage = _likely_stage(strategy, rankings, relevant, k)
    hit_value = float(observation.complete_recall)
    outcomes: list[CheckOutcome] = [
        # --- atomic counts: the micro denominators ------------------------
        outcome(
            f"retrieval.{strategy}.relevant_items_total_count",
            float(observation.relevant_total_count),
            passed=None,
        ),
        outcome(
            f"retrieval.{strategy}.relevant_items_retrieved_count",
            float(observation.relevant_retrieved_count),
            passed=None,
        ),
        outcome(
            f"retrieval.{strategy}.retrieved_items_count",
            float(observation.retrieved_count),
            passed=None,
        ),
        # --- coverage ------------------------------------------------------
        outcome(
            f"retrieval.{strategy}.hit",
            hit_value,
            passed=None if not observation.missed_ids else False,
            failure=None if not observation.missed_ids else FailureCategory.RETRIEVAL_MISS,
            explanation=(
                "complete recall: every labelled relevant chunk is in the top-k"
                if not observation.missed_ids
                else _miss_explanation(observation)
            ),
            evidence_refs=refs if observation.missed_ids else [],
            likely_stage=stage if observation.missed_ids else None,
        ),
        outcome(
            f"retrieval.{strategy}.miss_count",
            1.0 if observation.complete_miss else 0.0,
            passed=None,
            explanation="complete retrieval miss" if observation.complete_miss else "",
        ),
        # --- unconditional ranking quality ---------------------------------
        outcome(
            f"retrieval.{strategy}.mrr_at_k",
            observation.reciprocal_rank,
            passed=None,
        ),
        outcome(
            f"retrieval.{strategy}.ndcg_at_k",
            observation.ndcg_at_k,
            passed=None,
        ),
        outcome(
            f"retrieval.{strategy}.top1_relevant_rate",
            observation.top1_relevant,
            passed=None,
        ),
        # --- miss / unlabelled information ---------------------------------
        outcome(
            f"retrieval.{strategy}.unlabelled_retrieved_count",
            float(observation.unlabelled_retrieved_count),
            passed=None,
        ),
    ]

    # --- conditional ranking quality: the cohort is the metric name --------
    if observation.complete_recall == 1.0:
        top1_is_relevant = observation.top1_relevant == 1.0
        outcomes.append(
            outcome(
                f"retrieval.{strategy}.top1_relevant_rate_given_complete_recall",
                float(observation.top1_relevant),
                passed=None if top1_is_relevant else False,
                failure=None if top1_is_relevant else FailureCategory.RANKING_ERROR,
                explanation=(
                    "a relevant chunk was retrieved below an irrelevant chunk"
                    if not top1_is_relevant
                    else "top-ranked chunk is relevant"
                ),
                evidence_refs=refs,
                likely_stage=None if top1_is_relevant else stage,
                gating=False,
            )
        )
    return outcomes


def _likely_stage(
    strategy: str,
    rankings: dict[str, list[str]],
    relevant: set[str],
    k: int,
) -> str:
    """Which stage most plausibly caused a miss. Diagnostic only.

    Retained because ``likely_stage`` is part of a failure signature, so
    removing it would silently rewrite regression identity.
    """

    def hits(name: str) -> set[str]:
        return set(list(rankings.get(name) or [])[:k]).intersection(relevant)

    if strategy == "hybrid_rerank" and hits("hybrid") - hits("hybrid_rerank"):
        return "reranking"
    reranked_top_irrelevant = (
        top1_relevant(list(rankings.get("hybrid_rerank") or []), relevant, k) == 0.0
    )
    hybrid_top_ok = (
        hits("hybrid") and top1_relevant(list(rankings.get("hybrid") or []), relevant, k) == 1.0
    )
    if strategy == "hybrid_rerank" and reranked_top_irrelevant and hybrid_top_ok:
        return "reranking"
    if strategy == "hybrid" and (hits("lexical") | hits("semantic")) - hits("hybrid"):
        return "fusion"
    if strategy == "lexical" and hits("semantic") - hits("lexical"):
        return "lexical"
    if strategy == "semantic" and hits("lexical") - hits("semantic"):
        return "semantic"
    return "retrieval"


def _evidence_refs(observation: RetrievalObservation) -> list[str]:
    """Identifiers only — chunk ids and query id. Never patient data."""

    unlabelled = unlabelled_retrieved_ids(
        list(observation.retrieved_ids), set(observation.relevant_ids), observation.k
    )
    return [
        *[
            f"expected:{item}"
            for item in sorted(set(observation.relevant_ids) - set(observation.missed_ids))
        ],
        *[f"missed:{item}" for item in observation.missed_ids],
        *[f"retrieved:{observation.strategy}:{item}" for item in observation.retrieved_ids],
        # "unlabelled", not "false positive": the golden labels are not
        # asserted to be exhaustive.
        *[f"unlabelled_retrieved:{item}" for item in unlabelled],
    ]


def _miss_explanation(observation: RetrievalObservation) -> str:
    if len(observation.relevant_ids) > 1 and len(observation.missed_ids) < len(
        observation.relevant_ids
    ):
        return "evidence_fragmentation"
    return "relevant evidence was not in the top-k"
