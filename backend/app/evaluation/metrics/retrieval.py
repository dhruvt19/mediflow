"""Retrieval metric definitions and per-query observations.

Four dimensions are measured separately and never collapsed into one score:

* **coverage** — did retrieval find the relevant evidence? (``recall_at_k``)
* **ranking quality** — how early does relevant evidence appear?
  (``mrr_at_k``, ``ndcg_at_k``, ``top1_relevant``), evaluated **unconditionally**
* **conditional ranking** — same question restricted to an explicitly named
  cohort (``top1_relevant_rate_given_complete_recall``)
* **misses and unlabelled retrieval** — what went wrong (``miss_count``,
  ``unlabelled_retrieved_count``)

Undefined is never a score. A query with no relevant labels has no recall,
precision, MRR, nDCG or top-1 value: those are ``n/a``. A query whose relevant
evidence was completely missed is a **valid zero**, not ``n/a`` — that
distinction is the point of this module.

The Phase 5 implementations in ``app.rag.evaluation`` are left untouched so the
Phase 5 CLI keeps its historical semantics. These functions supersede them for
Phase 10 measurement and differ only where the old behaviour invented a value
for an undefined quantity.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from app.evaluation.models import NOT_APPLICABLE, MetricValue, is_number

__all__ = [
    "PairedStrategyComparison",
    "RETRIEVAL_STRATEGIES",
    "RetrievalObservation",
    "compare_strategies",
    "missed_ids",
    "ndcg_at_k",
    "observe_query",
    "precision_at_k",
    "recall_at_k",
    "reciprocal_rank",
    "retrieval_metric_values",
    "top1_relevant",
    "unlabelled_retrieved_ids",
]

#: Public strategy identities. Preserved from Phase 5: BM25, dense, hybrid RRF
#: and hybrid + reranker.
RETRIEVAL_STRATEGIES = ("lexical", "semantic", "hybrid", "hybrid_rerank")


def _applicable(relevant: set[str]) -> bool:
    """A query is applicable only when relevance labels exist.

    The Phase 5 golden dataset guarantees at least one expected chunk per query
    (``load_golden_retrieval_dataset`` refuses an empty list), so this is a
    guard for malformed input rather than a common case.
    """

    return bool(relevant)


def _top_k(retrieved: Sequence[str], k: int) -> list[str]:
    return list(retrieved)[:k]


def recall_at_k(retrieved: Sequence[str], relevant: set[str], k: int) -> MetricValue:
    """``|relevant ∩ top-k| / |relevant|``. A complete miss is ``0``, never ``n/a``.

    ``n/a`` only when there is nothing to retrieve (no relevance labels), where
    the quantity is 0/0 and therefore undefined.
    """

    if k < 1:
        raise ValueError("k must be >= 1")
    if not _applicable(relevant):
        return NOT_APPLICABLE
    hits = len(set(_top_k(retrieved, k)) & relevant)
    return float(hits) / float(len(relevant))


def precision_at_k(retrieved: Sequence[str], relevant: set[str], k: int) -> MetricValue:
    """``|relevant ∩ top-k| / |top-k|``.

    An **empty** result set has no retrieved items to be relevant or irrelevant,
    so precision is ``n/a`` there. That is not the same as a miss: a miss
    retrieved things and none of them were relevant, which is ``0``.
    """

    if k < 1:
        raise ValueError("k must be >= 1")
    ranked = _top_k(retrieved, k)
    if not ranked:
        return NOT_APPLICABLE
    hits = len(set(ranked) & relevant)
    return float(hits) / float(len(ranked))


def reciprocal_rank(retrieved: Sequence[str], relevant: set[str], k: int) -> MetricValue:
    """``1 / rank`` of the first relevant result, ``0`` when none is retrieved.

    Deliberately **not** conditioned on recall: a relevant result at rank 4
    scores ``1/4`` whether or not the other relevant labels were retrieved, and
    a total miss scores ``0``. The query is never dropped.
    """

    if k < 1:
        raise ValueError("k must be >= 1")
    if not _applicable(relevant):
        return NOT_APPLICABLE
    for rank, item in enumerate(_top_k(retrieved, k), start=1):
        if item in relevant:
            return 1.0 / float(rank)
    return 0.0


def ndcg_at_k(retrieved: Sequence[str], relevant: set[str], k: int) -> MetricValue:
    """Binary nDCG@K. Undefined (``n/a``) when there are no relevance labels.

    Gain is binary and discount is ``1/log2(rank+1)``; the ideal ranking places
    all relevant labels first. When ``|relevant| == 0`` the ideal DCG is zero and
    the ratio is 0/0, which is undefined — not ``0`` and certainly not ``1``.
    """

    if k < 1:
        raise ValueError("k must be >= 1")
    if not _applicable(relevant):
        return NOT_APPLICABLE
    ranked = _top_k(retrieved, k)
    dcg = sum(1.0 / math.log2(index + 2) for index, item in enumerate(ranked) if item in relevant)
    ideal = min(len(relevant), k)
    idcg = sum(1.0 / math.log2(index + 2) for index in range(ideal))
    if idcg == 0.0:
        return NOT_APPLICABLE
    return dcg / idcg


def top1_relevant(retrieved: Sequence[str], relevant: set[str], k: int) -> MetricValue:
    """Is the top-ranked result relevant? **Unconditional.**

    A complete miss is a valid ``0``: ``[B, C, D]`` against ``{A}`` is ``0`` and
    is never dropped for having zero recall. ``n/a`` only when the query has no
    relevance labels or nothing was retrieved at all.
    """

    if k < 1:
        raise ValueError("k must be >= 1")
    if not _applicable(relevant):
        return NOT_APPLICABLE
    ranked = _top_k(retrieved, k)
    if not ranked:
        return NOT_APPLICABLE
    return 1.0 if ranked[0] in relevant else 0.0


def complete_recall(retrieved: Sequence[str], relevant: set[str], k: int) -> MetricValue:
    """Every labelled relevant chunk is inside the top-K.

    The cohort flag for the conditional ranking metric. Derivable from
    ``recall_at_k == 1`` per query and retained because it is the condition
    those metrics are explicitly named after.
    """

    if not _applicable(relevant):
        return NOT_APPLICABLE
    return 1.0 if not missed_ids(retrieved, relevant, k) else 0.0


def missed_ids(retrieved: Sequence[str], relevant: set[str], k: int) -> list[str]:
    """Labelled relevant ids absent from the top-K. A non-empty list is a miss."""

    ranked = set(_top_k(retrieved, k))
    return sorted(relevant - ranked)


def unlabelled_retrieved_ids(retrieved: Sequence[str], relevant: set[str], k: int) -> list[str]:
    """Top-K ids that are not in the labelled relevant set.

    Named "unlabelled" rather than "false positive" on purpose: the golden
    dataset supplies expected chunk ids but does **not** assert that relevance
    labelling is exhaustive, so "not labelled" is not "wrong".
    """

    return [item for item in _top_k(retrieved, k) if item not in relevant]


@dataclass(frozen=True, slots=True)
class RetrievalObservation:
    """Everything one query contributes to one strategy.

    Retained per query so paired cross-strategy analysis is possible without
    re-running retrieval. Contains only synthetic identifiers — chunk ids and
    query ids — never patient data.
    """

    query_id: str
    strategy: str
    k: int
    retrieved_ids: tuple[str, ...]
    relevant_ids: tuple[str, ...]
    applicable: bool
    recall_at_k: MetricValue
    precision_at_k: MetricValue
    reciprocal_rank: MetricValue
    ndcg_at_k: MetricValue
    top1_relevant: MetricValue
    complete_recall: MetricValue
    complete_miss: bool
    relevant_retrieved_count: int
    relevant_total_count: int
    retrieved_count: int
    unlabelled_retrieved_count: int
    missed_ids: tuple[str, ...]


def observe_query(
    query_id: str,
    strategy: str,
    retrieved: Sequence[str],
    relevant: Iterable[str],
    k: int,
) -> RetrievalObservation:
    """Build one typed observation. Pure and deterministic.

    Duplicate retrieved ids are collapsed to their first position: a duplicate
    is not a second retrieval result and must not inflate a precision
    denominator.
    """

    deduped = list(dict.fromkeys(_top_k(list(retrieved), k)))
    labels = frozenset(str(item) for item in relevant)
    ranked = set(deduped)
    return RetrievalObservation(
        query_id=query_id,
        strategy=strategy,
        k=k,
        retrieved_ids=tuple(deduped),
        relevant_ids=tuple(sorted(labels)),
        applicable=_applicable(set(labels)),
        recall_at_k=recall_at_k(deduped, set(labels), k),
        precision_at_k=precision_at_k(deduped, set(labels), k),
        reciprocal_rank=reciprocal_rank(deduped, set(labels), k),
        ndcg_at_k=ndcg_at_k(deduped, set(labels), k),
        top1_relevant=top1_relevant(deduped, set(labels), k),
        complete_recall=complete_recall(deduped, set(labels), k),
        complete_miss=bool(labels) and not (ranked & labels),
        relevant_retrieved_count=len(ranked & labels),
        relevant_total_count=len(labels),
        retrieved_count=len(deduped),
        unlabelled_retrieved_count=len([item for item in deduped if item not in labels]),
        missed_ids=tuple(missed_ids(deduped, set(labels), k)),
    )


def retrieval_metric_values(
    retrieved: list[str],
    relevant: set[str],
    k: int,
) -> dict[str, MetricValue]:
    """Score one ranked list. Values are ``MetricValue``: a zero denominator is
    ``n/a``, never ``0`` and never ``1``."""

    return {
        "precision_at_k": precision_at_k(retrieved, relevant, k),
        "recall_at_k": recall_at_k(retrieved, relevant, k),
        "mrr_at_k": reciprocal_rank(retrieved, relevant, k),
        "ndcg_at_k": ndcg_at_k(retrieved, relevant, k),
    }


@dataclass(frozen=True, slots=True)
class PairedStrategyComparison:
    """Descriptive paired comparison of two strategies over shared queries.

    Reports measurements only. There is no winner field, no ranking of
    strategies, and **no significance claim**: with 15 golden queries a
    statistical test would manufacture confidence the data cannot support.
    """

    strategy_a: str
    strategy_b: str
    metric: str
    shared_query_count: int
    improved: int
    tied: int
    worsened: int
    median_delta: MetricValue
    mean_delta: MetricValue
    comparable: bool
    note: str


def compare_strategies(
    observations_a: Sequence[RetrievalObservation],
    observations_b: Sequence[RetrievalObservation],
    *,
    metric: str,
    minimum_shared_queries: int = 10,
) -> PairedStrategyComparison:
    """Paired per-query deltas over the two strategies' shared query set.

    Queries where either side is ``n/a`` are excluded from the pair rather than
    counted as zero. Below ``minimum_shared_queries`` the result is explicitly
    marked not comparable and carries the "insufficient sample" note: no
    strategy claim is licensed from a small dataset.
    """

    left = {item.query_id: item for item in observations_a}
    right = {item.query_id: item for item in observations_b}
    shared = sorted(set(left) & set(right))
    deltas: list[float] = []
    improved = tied = worsened = 0
    for query_id in shared:
        before = getattr(left[query_id], metric)
        after = getattr(right[query_id], metric)
        if not is_number(before) or not is_number(after):
            continue
        delta = float(after) - float(before)
        deltas.append(delta)
        if abs(delta) <= 1e-9:
            tied += 1
        elif delta > 0:
            improved += 1
        else:
            worsened += 1
    comparable = len(deltas) >= minimum_shared_queries
    ordered = sorted(deltas)
    median = (
        NOT_APPLICABLE
        if not ordered
        else (
            ordered[len(ordered) // 2]
            if len(ordered) % 2
            else (ordered[len(ordered) // 2 - 1] + ordered[len(ordered) // 2]) / 2
        )
    )
    mean = NOT_APPLICABLE if not ordered else float(sum(ordered)) / float(len(ordered))
    name_a = observations_a[0].strategy if observations_a else "a"
    name_b = observations_b[0].strategy if observations_b else "b"
    return PairedStrategyComparison(
        strategy_a=name_a,
        strategy_b=name_b,
        metric=metric,
        shared_query_count=len(deltas),
        improved=improved,
        tied=tied,
        worsened=worsened,
        median_delta=median,
        mean_delta=mean,
        comparable=comparable,
        note=(
            "descriptive paired results only; no statistical significance is "
            "claimed and no strategy is declared best or worst"
            if comparable
            else (
                f"insufficient sample for a ranking claim "
                f"(shared queries {len(deltas)} < {minimum_shared_queries})"
            )
        ),
    )
