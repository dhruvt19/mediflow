"""Step 9: retrieval evaluation.

Retrieval success and ranking quality are separate dimensions. Ranking quality
is unconditional: a complete retrieval miss scores 0 and is never dropped. A
conditional metric names its cohort. Undefined is never a score.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.evaluation.aggregation import aggregate_metrics
from app.evaluation.datasets.golden import load_golden_retrieval_dataset
from app.evaluation.datasets.models import EvaluationCase
from app.evaluation.evaluators.retrieval import RetrievalEvaluator
from app.evaluation.metric_contract import (
    METRIC_CONTRACTS,
    MetricAggregation,
    contract_for,
    derive_metric,
)
from app.evaluation.metrics.retrieval import (
    RETRIEVAL_STRATEGIES,
    compare_strategies,
    missed_ids,
    ndcg_at_k,
    observe_query,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
    top1_relevant,
)
from app.evaluation.models import NOT_APPLICABLE, CheckOutcome
from app.evaluation.paths import golden_dataset_path
from app.evaluation.taxonomy import MetricDirection

_A = "chunk-a"
_B = "chunk-b"
_C = "chunk-c"
_D = "chunk-d"
_E = "chunk-e"


# --- 1-3. recall ----------------------------------------------------------------------


def test_1_2_3_recall_hit_miss_and_partial() -> None:
    assert recall_at_k([_A, _B, _C], {_A}, 5) == pytest.approx(1.0)
    # A complete miss is a valid 0, never n/a.
    assert recall_at_k([_B, _C, _D], {_A}, 5) == pytest.approx(0.0)
    assert recall_at_k([_A, _B, _C], {_A, _B, _D}, 5) == pytest.approx(2 / 3)


def test_recall_is_not_applicable_without_relevance_labels() -> None:
    assert recall_at_k([_A], set(), 5) == NOT_APPLICABLE
    assert recall_at_k([], {_A}, 5) == pytest.approx(0.0)


# --- 4-5. precision -------------------------------------------------------------------


def test_4_precision_counts_relevant_over_retrieved() -> None:
    assert precision_at_k([_A, _B, _C], {_A, _B}, 5) == pytest.approx(2 / 3)


def test_5_precision_with_no_relevant_results_is_zero() -> None:
    assert precision_at_k([_B, _C, _D], {_A}, 5) == pytest.approx(0.0)


def test_21_precision_on_an_empty_result_set_is_not_applicable() -> None:
    """Nothing retrieved is 0/0 and undefined — not a miss and not a success."""

    assert precision_at_k([], {_A}, 5) == NOT_APPLICABLE


# --- 6-10. MRR ------------------------------------------------------------------------


def test_6_7_8_reciprocal_rank_at_first_second_and_kth() -> None:
    assert reciprocal_rank([_A, _B, _C], {_A}, 5) == pytest.approx(1.0)
    assert reciprocal_rank([_B, _A, _C], {_A}, 5) == pytest.approx(0.5)
    assert reciprocal_rank([_B, _C, _D, _E, _A], {_A}, 5) == pytest.approx(0.2)


def test_9_mrr_on_a_complete_miss_is_zero_not_dropped() -> None:
    assert reciprocal_rank([_B, _C, _D], {_A}, 5) == pytest.approx(0.0)


def test_10_mrr_does_not_require_full_recall() -> None:
    """Relevant at rank 4 with the other label missed is still 1/4."""

    value = reciprocal_rank([_B, _C, _D, _A], {_A, _Z}, 5)
    assert value == pytest.approx(0.25)


_Z = "chunk-z"


# --- 11-14. nDCG -----------------------------------------------------------------------


def test_11_ndcg_ideal_ranking_is_one() -> None:
    assert ndcg_at_k([_A, _B, _C], {_A, _B}, 5) == pytest.approx(1.0)


def test_12_ndcg_imperfect_ranking_is_below_one() -> None:
    assert ndcg_at_k([_C, _A, _B], {_A, _B}, 5) < 1.0


def test_13_ndcg_on_a_complete_miss_is_zero() -> None:
    assert ndcg_at_k([_C, _D, _E], {_A, _B}, 5) == pytest.approx(0.0)


def test_14_ndcg_with_no_relevance_labels_is_undefined() -> None:
    """0/0 is undefined: n/a, never 0.0 and never 1.0."""

    assert ndcg_at_k([_A], set(), 5) == NOT_APPLICABLE
    assert ndcg_at_k([], set(), 5) == NOT_APPLICABLE


# --- 15-16. unconditional top-1 ----------------------------------------------------------


def test_15_top1_on_a_complete_miss_is_a_valid_zero() -> None:
    """The query is NOT excluded for having zero recall."""

    assert top1_relevant([_B, _C, _D], {_A}, 5) == pytest.approx(0.0)


def test_16_top1_hit_is_one() -> None:
    assert top1_relevant([_A, _B, _C], {_A}, 5) == pytest.approx(1.0)


# --- 17-19. conditional cohorts -----------------------------------------------------------


def test_17_18_conditional_metric_exposes_its_cohort_and_denominator() -> None:
    hit = observe_query("q1", "lexical", [_A, _B], {_A}, 5)
    partial = observe_query("q2", "lexical", [_B, _A], {_A, _C}, 5)
    miss = observe_query("q3", "lexical", [_B, _C], {_A}, 5)
    assert hit.complete_recall == 1.0
    assert partial.complete_recall == 0.0
    assert miss.complete_recall == 0.0
    # Only the complete-recall query belongs to the conditional cohort.
    contract = contract_for("retrieval.lexical.top1_relevant_rate_given_complete_recall")
    assert "complete recall" in contract.applicable_cohort
    assert contract.derived_from is None
    # The unconditional metric keeps every applicable query.
    assert contract_for("retrieval.lexical.top1_relevant_rate").applicable_cohort
    assert (
        "complete recall"
        not in contract_for("retrieval.lexical.top1_relevant_rate").applicable_cohort
    )


def test_19_recall_and_ranking_use_distinct_cohorts() -> None:
    recall = contract_for("retrieval.lexical.recall_at_k")
    conditional = contract_for("retrieval.lexical.top1_relevant_rate_given_complete_recall")
    assert recall.applicable_cohort != conditional.applicable_cohort
    assert recall.aggregation == MetricAggregation.RATIO_OF_SUMS
    assert conditional.aggregation == MetricAggregation.MEAN


# --- 20. misses --------------------------------------------------------------------------


def test_20_a_complete_miss_remains_visible() -> None:
    observation = observe_query("q", "semantic", [_B, _C, _D], {_A}, 5)
    assert observation.complete_miss is True
    assert observation.missed_ids == (_A,)
    assert observation.recall_at_k == pytest.approx(0.0)
    assert observation.reciprocal_rank == pytest.approx(0.0)
    assert observation.ndcg_at_k == pytest.approx(0.0)
    assert observation.top1_relevant == pytest.approx(0.0)
    assert missed_ids([_B, _C, _D], {_A}, 5) == [_A]


# --- 22-24. degenerate inputs ------------------------------------------------------------


def test_22_duplicate_retrieved_ids_do_not_inflate_the_denominator() -> None:
    observation = observe_query("q", "hybrid", [_A, _A, _A], {_A}, 5)
    assert observation.retrieved_count == 1
    assert observation.precision_at_k == pytest.approx(1.0)
    assert observation.unlabelled_retrieved_count == 0


def test_23_24_missing_or_absent_relevance_labels_are_not_applicable() -> None:
    for labels in (set(), set()):
        assert recall_at_k([_A], labels, 5) == NOT_APPLICABLE
        assert reciprocal_rank([_A], labels, 5) == NOT_APPLICABLE
        assert ndcg_at_k([_A], labels, 5) == NOT_APPLICABLE
        assert top1_relevant([_A], labels, 5) == NOT_APPLICABLE
    observation = observe_query("q", "hybrid", [_A], [], 5)
    assert observation.applicable is False


# --- 25. no vacuous perfection -------------------------------------------------------------


def test_25_no_vacuous_perfection_for_empty_cohorts() -> None:
    assert ndcg_at_k([_A], set(), 5) != 1.0
    assert precision_at_k([], {_A}, 5) != 1.0
    assert recall_at_k([], set(), 5) != 1.0
    assert top1_relevant([], {_A}, 5) != 1.0


# --- 26. execution failure is not retrieval failure -----------------------------------------


def test_26_execution_failure_is_not_a_retrieval_failure() -> None:
    """A source that raises propagates; it is never recorded as a miss."""

    class _Exploding:
        def rankings_for(self, case: object, *, k: int) -> dict[str, list[str]]:
            _ = (case, k)
            raise RuntimeError("index unavailable")

    case = _retrieval_case("q1", [_A], {"lexical": [_A]})
    with pytest.raises(RuntimeError):
        RetrievalEvaluator(_Exploding()).evaluate(case, k=5)


def _retrieval_case(case_id: str, relevant: list[str], rankings: dict[str, list[str]]):
    return EvaluationCase(
        case_id=case_id,
        case_type="retrieval_hard",
        tags=["retrieval"],
        input={"query": "synthetic query", "strategy_rankings": rankings},
        expected={"evidence_ids": relevant},
        metadata={"synthetic": True, "deidentified": True},
    )


# --- 27-28. sample size and denominators ----------------------------------------------------


def test_27_28_sample_size_unit_differs_from_the_metric_denominator() -> None:
    """A sum of relevant items is contributed to by queries."""

    count = contract_for("retrieval.lexical.relevant_items_retrieved_count")
    assert count.aggregation == MetricAggregation.SUM
    assert count.sample_size_unit == "queries"
    assert count.unit_of_analysis == "one relevant item"

    recall = contract_for("retrieval.lexical.recall_at_k")
    assert recall.sample_size_unit == "relevant items"
    assert "relevant_items_total_count" in recall.denominator

    precision = contract_for("retrieval.lexical.precision_at_k")
    assert precision.sample_size_unit == "retrieved items"
    assert "retrieved_items_count" in precision.denominator

    assert contract_for("retrieval.lexical.mrr_at_k").sample_size_unit == "queries"


# --- 29-31. micro, macro, no double aggregation ----------------------------------------------


def test_29_recall_is_micro_over_relevant_items_not_a_mean_of_query_rates() -> None:
    """Query A retrieved 1/1, query B retrieved 10/12: micro is 11/13."""

    metrics = {
        "retrieval.lexical.relevant_items_retrieved_count": 11.0,
        "retrieval.lexical.relevant_items_total_count": 13.0,
    }
    micro = derive_metric("retrieval.lexical.recall_at_k", metrics)
    assert micro == pytest.approx(11 / 13)
    assert micro != pytest.approx((1.0 + 10 / 12) / 2)


def test_30_macro_metrics_average_per_query_values() -> None:
    rows = [
        ("q1", "t", CheckOutcome(metric="retrieval.lexical.mrr_at_k", value=1.0)),
        ("q2", "t", CheckOutcome(metric="retrieval.lexical.mrr_at_k", value=0.5)),
    ]
    assert aggregate_metrics(rows)["retrieval.lexical.mrr_at_k"] == pytest.approx(0.75)


def test_31_per_case_rate_rows_never_feed_a_micro_rate() -> None:
    rows = [
        (
            "q1",
            "t",
            CheckOutcome(metric="retrieval.lexical.relevant_items_retrieved_count", value=1.0),
        ),
        ("q1", "t", CheckOutcome(metric="retrieval.lexical.relevant_items_total_count", value=1.0)),
        (
            "q2",
            "t",
            CheckOutcome(metric="retrieval.lexical.relevant_items_retrieved_count", value=10.0),
        ),
        (
            "q2",
            "t",
            CheckOutcome(metric="retrieval.lexical.relevant_items_total_count", value=12.0),
        ),
        # A stale rate row must not be averaged in as a third observation.
        ("q2", "t", CheckOutcome(metric="retrieval.lexical.recall_at_k", value=0.0)),
    ]
    metrics = aggregate_metrics(rows)
    assert metrics["retrieval.lexical.recall_at_k"] == pytest.approx(11 / 13)


# --- 32-33. paired observations and ordering -------------------------------------------------


def test_32_per_query_observations_support_paired_analysis() -> None:
    observation = observe_query("q1", "hybrid_rerank", [_A, _B], {_A, _C}, 5)
    assert observation.query_id == "q1"
    assert observation.strategy == "hybrid_rerank"
    assert observation.retrieved_ids == (_A, _B)
    assert observation.relevant_ids == (_A, _C)
    assert observation.relevant_retrieved_count == 1
    assert observation.relevant_total_count == 2
    assert observation.missed_ids == (_C,)


def test_33_strategy_ordering_is_deterministic() -> None:
    assert RETRIEVAL_STRATEGIES == ("lexical", "semantic", "hybrid", "hybrid_rerank")
    first = observe_query("q", "lexical", [_A], {_A}, 5)
    second = observe_query("q", "lexical", [_A], {_A}, 5)
    assert first == second


# --- 34-37. contracts ------------------------------------------------------------------------


def test_34_35_36_37_retrieval_contracts_are_registered_and_explicit() -> None:
    expected_suffixes = {
        "relevant_items_total_count",
        "relevant_items_retrieved_count",
        "retrieved_items_count",
        "recall_at_k",
        "precision_at_k",
        "hit",
        "miss_count",
        "mrr_at_k",
        "ndcg_at_k",
        "top1_relevant_rate",
        "top1_relevant_rate_given_complete_recall",
        "unlabelled_retrieved_count",
    }
    for strategy in RETRIEVAL_STRATEGIES:
        for suffix in expected_suffixes:
            name = f"retrieval.{strategy}.{suffix}"
            contract = METRIC_CONTRACTS.get(name)
            assert contract is not None, name
            assert contract.direction in set(MetricDirection), name
            assert contract.aggregation in {
                MetricAggregation.MEAN,
                MetricAggregation.SUM,
                MetricAggregation.RATIO_OF_SUMS,
            }, name
            assert contract.sample_size_unit, name


def test_recall_and_precision_are_ratio_of_sums() -> None:
    assert contract_for("retrieval.lexical.recall_at_k").aggregation == (
        MetricAggregation.RATIO_OF_SUMS
    )
    assert contract_for("retrieval.lexical.precision_at_k").aggregation == (
        MetricAggregation.RATIO_OF_SUMS
    )


def test_43_no_strategy_winner_or_ranking_logic() -> None:
    from app.evaluation.metrics.retrieval import PairedStrategyComparison

    fields = set(PairedStrategyComparison.__dataclass_fields__)
    assert fields.isdisjoint({"winner", "best", "worst", "rank", "score"})
    comparison = compare_strategies([], [], metric="mrr_at_k")
    assert comparison.comparable is False
    assert "insufficient sample" in comparison.note


# --- 38-39. regression compatibility ----------------------------------------------------------


def test_38_39_metric_definition_changes_are_detected_by_the_contract() -> None:
    """Step 8 fingerprints cover aggregation, direction and sample-size unit."""

    from app.evaluation.regression import MetricContractSnapshot, metric_contract_fingerprint

    contract = contract_for("retrieval.lexical.recall_at_k")
    snapshot = MetricContractSnapshot(
        aggregation=contract.aggregation,
        direction=contract.direction,
        sample_size_unit=contract.sample_size_unit,
        unit_of_analysis=contract.unit_of_analysis,
        derived_from=list(contract.derived_from or ()),
        fingerprint=metric_contract_fingerprint(contract),
    )
    assert snapshot.mismatch_reason(contract) is None
    changed = snapshot.model_copy(update={"aggregation": "mean"})
    assert changed.mismatch_reason(contract) is not None


def test_45_conditional_metric_reporting_exposes_its_cohort() -> None:
    contract = contract_for("retrieval.hybrid.top1_relevant_rate_given_complete_recall")
    assert "complete recall" in contract.applicable_cohort
    assert "given_complete_recall" in contract.name


def test_46_evaluation_artifacts_carry_identifiers_only() -> None:
    observation = observe_query("golden-q01", "hybrid", [_A], {_A}, 5)
    blob = repr(observation) + repr(_evidence_refs_sample())
    for phi in ("patient", "Jordan", "date_of_birth", "phone", "mrn"):
        assert phi not in blob


def _evidence_refs_sample() -> list[str]:
    return ["expected:chunk-a", "missed:chunk-b", "retrieved:hybrid:chunk-a"]


# --- 40-42. golden dataset and existing behaviour ----------------------------------------------


def test_40_phase5_golden_dataset_is_unchanged() -> None:
    path = golden_dataset_path()
    before = path.read_bytes()
    dataset = load_golden_retrieval_dataset()
    assert path.read_bytes() == before
    assert len(dataset.cases) == 15
    assert all(case.expected.get("evidence_ids") for case in dataset.cases)
    assert len({case.case_id for case in dataset.cases}) == 15
    assert all(case.case_id.startswith("golden-") for case in dataset.cases)
    assert all(case.metadata.get("source_dataset") == "phase5_golden" for case in dataset.cases)


def test_40b_golden_loader_refuses_a_query_without_labels() -> None:
    """The dataset contract guarantees at least one relevant item per query."""

    import json

    from app.evaluation.datasets.loader import load_dataset as _load
    from app.evaluation.errors import DatasetValidationError

    payload = json.loads(golden_dataset_path().read_text(encoding="utf-8"))
    payload["queries"][0]["expected_chunk_ids"] = []
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        bad = Path(tmp) / "golden.json"
        bad.write_text(json.dumps(payload), encoding="utf-8")
        with pytest.raises(DatasetValidationError, match="no expected chunks"):
            load_golden_retrieval_dataset(bad)
    _ = _load


def test_41_42_all_four_strategies_are_scored_on_the_fixture_dataset() -> None:
    from app.evaluation.datasets.loader import load_dataset
    from app.evaluation.evaluators.ranking import CapturedRankingSource
    from app.evaluation.paths import dataset_path

    dataset = load_dataset(dataset_path())
    case = next(item for item in dataset.cases if item.case_id == "ret-q01-aligned")
    outcomes = RetrievalEvaluator(CapturedRankingSource()).evaluate(case, k=5)
    seen = {name.split(".")[1] for name in {item.metric for item in outcomes}}
    assert seen == set(RETRIEVAL_STRATEGIES)


def test_44_reporting_includes_denominators_and_cohorts() -> None:
    from app.core.config import Settings
    from app.evaluation.configuration import load_configuration
    from app.evaluation.datasets.loader import load_dataset
    from app.evaluation.evaluators.ranking import CapturedRankingSource
    from app.evaluation.paths import dataset_path
    from app.evaluation.reporting import render_text
    from app.evaluation.runner import EvaluationRunner, evaluators_for_suite, manifest_from_settings

    report = EvaluationRunner(
        load_configuration(),
        evaluators_for_suite("all", CapturedRankingSource()),
        manifest_from_settings(Settings(), ranking_source="captured_fixture"),
        suites=["all"],
    ).run(load_dataset(dataset_path()))
    rendered = render_text(report)
    assert "Retrieval metrics" in rendered
    assert "cohort = queries with complete recall" in rendered
    assert "denominator = relevant items" in rendered
    assert "denominator = retrieved items" in rendered
    assert "relevant items" in rendered and "retrieved items" in rendered
