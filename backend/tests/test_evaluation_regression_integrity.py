"""Step 8: regression integrity.

Two runs are compared only when they measure the same thing. When they are not,
the result is ``incomparable`` with a typed reason — never an invented
"improved" or "degraded".
"""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.evaluation.configuration import load_configuration
from app.evaluation.datasets.loader import load_dataset
from app.evaluation.errors import BaselineMismatchError, EvaluationConfigurationError
from app.evaluation.evaluators.ranking import CapturedRankingSource
from app.evaluation.metric_contract import contract_for
from app.evaluation.models import (
    NOT_APPLICABLE,
    EvaluationFailure,
    EvaluationRunReport,
)
from app.evaluation.paths import dataset_path
from app.evaluation.provenance import (
    DIMENSION_CLASSES,
    ComparabilityReason,
    DimensionClass,
    RunProvenance,
    acceptance_fingerprint,
    comparability_fingerprint,
    dataset_fingerprint,
)
from app.evaluation.regression import (
    EvaluationBaseline,
    MetricContractSnapshot,
    baseline_from_report,
    compare_to_baseline,
    failure_signature,
)
from app.evaluation.runner import (
    EvaluationRunner,
    evaluators_for_suite,
    manifest_from_settings,
)
from app.evaluation.taxonomy import MetricDirection

_CONFIG = load_configuration()


def _report(
    metrics: dict[str, float | str],
    *,
    sample_sizes: dict[str, int] | None = None,
    failures: list[EvaluationFailure] | None = None,
    summary: dict[str, object] | None = None,
    dataset_version: str = "1.1.0",
    evaluator_version: str = "2.0.0",
    **overrides: object,
) -> EvaluationRunReport:
    base: dict[str, object] = {
        "run_id": "run-reg",
        "created_at": "2026-01-01T00:00:00+00:00",
        "dataset": {"name": "mediflow_ai_eval", "version": dataset_version},
        "model": {"provider": "p", "model": "m"},
        "corpus_version": "1.0.0",
        "embedding_model": "e",
        "reranker_model": "r",
        "prompt_versions": ["documentation_draft.v1"],
        "evaluator_version": evaluator_version,
        "metric_configuration": {"k": 5, "metrics": {"schema_validity": {"minimum": 1.0}}},
        "live_llm": False,
        "ranking_source": "captured_fixture",
        "nondeterminism": "",
        "suites": ["all"],
        "metrics": metrics,
        "failures": failures or [],
        "summary": {"gate": "pass", "metric_n": sample_sizes or {}, **(summary or {})},
        "observations": [],
        "dataset_fingerprint": "dataset-fingerprint-a",
    }
    base.update(overrides)
    return EvaluationRunReport.model_validate(base)


def _baseline(report: EvaluationRunReport, **overrides: object) -> EvaluationBaseline:
    payload = baseline_from_report(report).model_dump()
    payload.update(overrides)
    return EvaluationBaseline.model_validate(payload)


def _compare(report: EvaluationRunReport, baseline: EvaluationBaseline, **kwargs: object):
    return compare_to_baseline(report, baseline, _CONFIG, **kwargs)


# --- 1-6. directional classification ------------------------------------------------------


def test_1_same_values_are_unchanged() -> None:
    report = _report({"factual_support_rate_micro": 0.9})
    result = _compare(report, _baseline(_report({"factual_support_rate_micro": 0.9})))
    (item,) = result.metrics
    assert item.status == "unchanged"
    assert item.delta == pytest.approx(0.0)


def test_2_3_higher_is_better_direction() -> None:
    contract = contract_for("factual_support_rate_micro")
    assert contract.direction is MetricDirection.HIGHER_IS_BETTER
    up = _compare(
        _report({"factual_support_rate_micro": 0.95}),
        _baseline(_report({"factual_support_rate_micro": 0.92})),
    )
    assert up.metrics[0].status == "improved"
    down = _compare(
        _report({"factual_support_rate_micro": 0.92}),
        _baseline(_report({"factual_support_rate_micro": 0.95})),
    )
    assert down.metrics[0].status == "degraded"


def test_4_5_lower_is_better_direction() -> None:
    contract = contract_for("contradiction_rate_micro")
    assert contract.direction is MetricDirection.LOWER_IS_BETTER
    down = _compare(
        _report({"contradiction_rate_micro": 0.05}),
        _baseline(_report({"contradiction_rate_micro": 0.10})),
    )
    assert down.metrics[0].status == "improved"
    up = _compare(
        _report({"contradiction_rate_micro": 0.10}),
        _baseline(_report({"contradiction_rate_micro": 0.05})),
    )
    assert up.metrics[0].status == "degraded"


def test_6_non_directional_change_is_changed_not_improved() -> None:
    contract = contract_for("claim_count_total")
    assert contract.direction is MetricDirection.NOT_DIRECTIONAL
    result = _compare(
        _report({"claim_count_total": 20.0}),
        _baseline(_report({"claim_count_total": 13.0})),
    )
    (item,) = result.metrics
    assert item.status == "changed"
    assert item.gating_regression is False


def test_7_unknown_metric_is_a_configuration_error() -> None:
    with pytest.raises(EvaluationConfigurationError, match="Unknown metric"):
        _compare(
            _report({"a_metric_nobody_declares": 1.0}),
            _baseline(_report({"a_metric_nobody_declares": 1.0})),
        )


# --- 8-12. N/A and unavailable ------------------------------------------------------------


def test_8_9_10_not_applicable_is_incomparable() -> None:
    cases = (
        (
            {"factual_support_rate_micro": 0.9},
            {"factual_support_rate_micro": NOT_APPLICABLE},
            ComparabilityReason.N_A_BASELINE,
        ),
        (
            {"factual_support_rate_micro": NOT_APPLICABLE},
            {"factual_support_rate_micro": 0.9},
            ComparabilityReason.N_A_CANDIDATE,
        ),
        (
            {"factual_support_rate_micro": NOT_APPLICABLE},
            {"factual_support_rate_micro": NOT_APPLICABLE},
            ComparabilityReason.N_A_BOTH,
        ),
    )
    for candidate, base, expected in cases:
        result = _compare(_report(candidate), _baseline(_report(base)))
        (item,) = result.incomparable_metrics
        assert item.status == "incomparable"
        assert item.reason == expected.value
        assert result.metrics == []


def test_11_12_unavailable_metric_is_incomparable() -> None:
    missing_from_baseline = _compare(
        _report({"factual_support_rate_micro": 0.9, "documentation_completeness": 1.0}),
        _baseline(_report({"factual_support_rate_micro": 0.9})),
    )
    reasons = {item.metric: item.reason for item in missing_from_baseline.incomparable_metrics}
    assert reasons["documentation_completeness"] == "unavailable_baseline"

    missing_from_candidate = _compare(
        _report({"factual_support_rate_micro": 0.9}),
        _baseline(_report({"factual_support_rate_micro": 0.9, "documentation_completeness": 1.0})),
    )
    reasons = {item.metric: item.reason for item in missing_from_candidate.incomparable_metrics}
    assert reasons["documentation_completeness"] == "unavailable_candidate"


# --- 13-14. sample size --------------------------------------------------------------------


def test_13_14_insufficient_or_missing_sample_is_incomparable() -> None:
    metric = "reliability.latency_ms.p50_success"
    for sample, reason in (
        (3, ComparabilityReason.INSUFFICIENT_SAMPLE.value),
        (None, ComparabilityReason.MISSING_PROVENANCE.value),
    ):
        sizes = {metric: sample} if sample is not None else {}
        report = _report({metric: 50.0}, sample_sizes=sizes)
        baseline = _baseline(
            _report({metric: 100.0}, sample_sizes=sizes),
            metric_n={metric: 20} if sample is not None else {},
        )
        result = _compare(report, baseline)
        (item,) = result.incomparable_metrics
        assert item.metric == metric
        assert item.reason == reason
        assert item.baseline_n == (20 if sample is not None else None)


def test_37_sample_size_units_are_reported_on_both_sides() -> None:
    """A micro rate's ``n`` is its summed denominator, not a case count."""

    metrics = {"factual_support_rate_micro": 0.9, "claim_count_total": 25.0}
    report = _report(metrics, sample_sizes={"claim_count_total": 25})
    baseline_metrics = {"factual_support_rate_micro": 0.8, "claim_count_total": 13.0}
    baseline = _baseline(_report(baseline_metrics, sample_sizes={"claim_count_total": 13}))
    result = _compare(report, baseline)
    by_name = {item.metric: item for item in result.metrics}
    item = by_name["factual_support_rate_micro"]
    assert item.sample_size_unit == "claims"
    assert item.candidate_n == 25
    assert item.baseline_n == 13
    assert item.direction is MetricDirection.HIGHER_IS_BETTER


# --- 15-16. identity mismatches -------------------------------------------------------------


def test_15_dataset_mismatch_refuses_the_comparison() -> None:
    report = _report({"factual_support_rate_micro": 0.9})
    baseline = _baseline(report, dataset_version="9.9.9", dataset_fingerprint="different")
    with pytest.raises(BaselineMismatchError) as excinfo:
        _compare(report, baseline)
    assert excinfo.value.reason is ComparabilityReason.DATASET_MISMATCH


def test_16_evaluator_version_mismatch_refuses_the_comparison() -> None:
    report = _report({"factual_support_rate_micro": 0.9}, evaluator_version="2.1.0")
    baseline = _baseline(report, evaluator_version="2.0.0")
    with pytest.raises(BaselineMismatchError) as excinfo:
        _compare(report, baseline)
    assert excinfo.value.reason is ComparabilityReason.EVALUATOR_VERSION_MISMATCH


# --- 17-20. contract compatibility -----------------------------------------------------------


def _with_snapshot(report: EvaluationRunReport, **changes: object) -> EvaluationBaseline:
    baseline = _baseline(report)
    snapshots = dict(baseline.metric_contract_snapshots)
    original = snapshots["factual_support_rate_micro"]
    payload = original.model_dump()
    payload.update(changes)
    snapshots["factual_support_rate_micro"] = MetricContractSnapshot.model_validate(payload)
    return baseline.model_copy(update={"metric_contract_snapshots": snapshots})


def test_17_18_19_20_contract_mismatch_is_incomparable_with_a_precise_reason() -> None:
    report = _report({"factual_support_rate_micro": 0.9})
    for changes, expected in (
        ({"aggregation": "mean"}, ComparabilityReason.AGGREGATION_MISMATCH),
        ({"direction": MetricDirection.LOWER_IS_BETTER}, ComparabilityReason.DIRECTION_MISMATCH),
        ({"sample_size_unit": "cases"}, ComparabilityReason.SAMPLE_SIZE_UNIT_MISMATCH),
        ({"unit_of_analysis": "one case"}, ComparabilityReason.SAMPLE_SIZE_UNIT_MISMATCH),
    ):
        result = _compare(report, _with_snapshot(report, **changes))
        (item,) = result.incomparable_metrics
        assert item.reason == expected.value, changes
        assert item.status == "incomparable"
        assert result.metrics == []


def test_39_metric_definition_change_invalidates_comparison() -> None:
    """A changed contract fingerprint alone is enough to refuse."""

    report = _report({"factual_support_rate_micro": 0.9})
    baseline = _with_snapshot(report, fingerprint="a-different-contract-fingerprint")
    result = _compare(report, baseline)
    (item,) = result.incomparable_metrics
    assert item.reason == ComparabilityReason.METRIC_CONTRACT_MISMATCH.value


# --- 21. experimental changes remain comparable ----------------------------------------------


def test_21_model_and_prompt_changes_are_the_experiment() -> None:
    base = _report({"factual_support_rate_micro": 0.9})
    candidate = _report(
        {"factual_support_rate_micro": 0.95},
        model={"provider": "opencode", "model": "glm-5.3-flash"},
        prompt_versions=["documentation_draft.v2"],
        embedding_model="another-embedding",
        corpus_version="1.1.0",
    )
    result = _compare(candidate, _baseline(base))
    assert result.comparability.comparable is True
    assert result.metrics[0].status == "improved"
    assert set(result.comparability.experimental_differences) == {
        "corpus_version",
        "embedding_model",
        "llm_model",
        "llm_provider",
        "prompt_versions",
    }


def test_21b_evaluation_mode_change_is_not_an_experiment() -> None:
    """A fixture run and a live run measure different things."""

    base = _report({"factual_support_rate_micro": 0.9})
    candidate = _report({"factual_support_rate_micro": 0.95}, live_llm=True)
    with pytest.raises(BaselineMismatchError) as excinfo:
        _compare(candidate, _baseline(base))
    assert excinfo.value.reason is ComparabilityReason.MEASUREMENT_PROVENANCE_MISMATCH


# --- 22-25. fingerprint determinism -----------------------------------------------------------


def _provenance(**overrides: object) -> RunProvenance:
    base: dict[str, object] = {
        "evaluator_version": "2.0.0",
        "dataset_name": "mediflow_ai_eval",
        "dataset_version": "1.1.0",
        "dataset_fingerprint": "abc",
        "live_llm": False,
        "ranking_source": "captured_fixture",
        "measurement_configuration": {"k": 5, "strict_informational": False},
        "llm_provider": "p",
        "llm_model": "m",
        "prompt_versions": ["documentation_draft.v1"],
        "embedding_model": "e",
        "reranker_model": "r",
        "corpus_version": "1.0.0",
    }
    base.update(overrides)
    return RunProvenance.model_validate(base)


def test_22_identical_provenance_has_an_identical_fingerprint() -> None:
    assert comparability_fingerprint(_provenance()) == comparability_fingerprint(_provenance())


def test_23_fingerprint_changes_when_measurement_provenance_changes() -> None:
    original = comparability_fingerprint(_provenance())
    for overrides in (
        {"evaluator_version": "2.1.0"},
        {"dataset_version": "1.2.0"},
        {"dataset_fingerprint": "def"},
        {"live_llm": True},
        {"ranking_source": "live_index"},
        {"measurement_configuration": {"k": 9, "strict_informational": False}},
    ):
        assert comparability_fingerprint(_provenance(**overrides)) != original, overrides


def test_23b_fingerprint_ignores_experimental_provenance() -> None:
    """An experimental change must not invalidate the measurement."""

    original = comparability_fingerprint(_provenance())
    for overrides in (
        {"llm_model": "a-new-model"},
        {"llm_provider": "another-provider"},
        {"prompt_versions": ["documentation_draft.v2"]},
        {"embedding_model": "another-embedding"},
        {"reranker_model": "another-reranker"},
        {"corpus_version": "9.9.9"},
    ):
        assert comparability_fingerprint(_provenance(**overrides)) == original, overrides


def test_24_fingerprint_ignores_transient_metadata() -> None:
    """Run ids, timestamps and paths are not part of identity."""

    assert comparability_fingerprint(_provenance()) == comparability_fingerprint(_provenance())
    a = _report({"factual_support_rate_micro": 0.9}, run_id="run-a", created_at="2020-01-01")
    b = _report({"factual_support_rate_micro": 0.9}, run_id="run-b", created_at="2030-12-31")
    assert a.dataset_fingerprint == b.dataset_fingerprint
    assert (
        baseline_from_report(a).comparability_fingerprint
        == baseline_from_report(b).comparability_fingerprint
    )


def test_25_serialization_order_does_not_alter_the_fingerprint() -> None:
    first = _provenance(measurement_configuration={"k": 5, "strict_informational": False})
    second = _provenance(measurement_configuration={"strict_informational": False, "k": 5})
    assert comparability_fingerprint(first) == comparability_fingerprint(second)
    assert dataset_fingerprint(_FakeDataset()) == dataset_fingerprint(_FakeDataset())


class _FakeCase:
    def __init__(self, payload: dict[str, object]) -> None:
        self._payload = payload

    def model_dump(self, *, mode: str) -> dict[str, object]:
        _ = mode
        return self._payload


class _FakeDataset:
    name = "mediflow_ai_eval"
    version = "1.1.0"

    @property
    def cases(self) -> list[_FakeCase]:
        return [_FakeCase({"case_id": "a"}), _FakeCase({"case_id": "b"})]


# --- 26-29. failure signatures ---------------------------------------------------------------


def test_26_failure_signature_is_canonical_and_stable() -> None:
    failure = EvaluationFailure(
        case_id="case-1",
        evaluator="grounding",
        metric="claim_support",
        value=0.0,
        explanation="anything at all",
        evidence_refs=["x"],
        gating=True,
    )
    assert failure_signature(failure) == "case-1|none|claim_support|"
    assert failure_signature(failure) == failure_signature(failure.model_copy(update={}))


def test_27_new_fixed_and_persistent_failures() -> None:
    a = EvaluationFailure(
        case_id="A", evaluator="e", metric="m", value=0.0, explanation="", gating=True
    )
    b = EvaluationFailure(
        case_id="B", evaluator="e", metric="m", value=0.0, explanation="", gating=True
    )
    c = EvaluationFailure(
        case_id="C", evaluator="e", metric="m", value=0.0, explanation="", gating=True
    )
    report = _report({"factual_support_rate_micro": 0.9}, failures=[b, c])
    baseline = _baseline(_report({"factual_support_rate_micro": 0.9}, failures=[a, b]))
    result = _compare(report, baseline)
    assert result.fixed_failures == [failure_signature(a)]
    assert result.unchanged_failures == [failure_signature(b)]
    assert result.introduced_failures == [failure_signature(c)]


def test_28_29_reintroduced_and_retired_signatures() -> None:
    retired = EvaluationFailure(
        case_id="old-bug",
        evaluator="e",
        metric="m",
        value=0.0,
        explanation="",
        gating=True,
    )
    signature = failure_signature(retired)
    fresh = EvaluationFailure(
        case_id="new-bug", evaluator="e", metric="m", value=0.0, explanation="", gating=True
    )
    report = _report({"factual_support_rate_micro": 0.9}, failures=[retired, fresh])
    baseline = _baseline(_report({"factual_support_rate_micro": 0.9}))
    result = _compare(report, baseline, retired_signatures=[signature])
    assert result.reintroduced_failures == [signature]
    # A retired signature must not also be counted as a brand-new failure.
    assert signature not in result.introduced_failures
    assert failure_signature(fresh) in result.introduced_failures
    assert result.gating_regressed is True


def test_27b_run_level_threshold_misses_are_not_case_failures() -> None:
    run_level = EvaluationFailure(
        case_id="_run",
        evaluator="thresholds",
        metric="forbidden_fact_absent",
        value=0.0,
        explanation="required threshold missed",
        gating=True,
    )
    baseline = _baseline(_report({"factual_support_rate_micro": 0.9}, failures=[run_level]))
    assert baseline.failure_signatures == []
    report = _report({"factual_support_rate_micro": 0.9}, failures=[run_level])
    result = _compare(report, baseline)
    assert result.introduced_failures == []
    assert result.unchanged_failures == []


# --- 30-32. baseline write policy and immutability ----------------------------------------------


def test_30_baseline_cannot_be_written_from_a_failing_run() -> None:
    failing = _report({"factual_support_rate_micro": 0.9}, summary={"gate": "fail"})
    with pytest.raises(BaselineMismatchError, match="gate is 'fail'"):
        baseline_from_report(failing)


def test_31_baseline_cannot_be_written_from_an_incomplete_run() -> None:
    incomplete = _report(
        {"factual_support_rate_micro": 0.9},
        summary={"gate": "pass", "safety_status": "incomplete"},
    )
    with pytest.raises(BaselineMismatchError, match="safety status is 'incomplete'"):
        baseline_from_report(incomplete)
    failed = _report(
        {"factual_support_rate_micro": 0.9},
        summary={"gate": "pass", "safety_status": "fail"},
    )
    with pytest.raises(BaselineMismatchError, match="safety status is 'fail'"):
        baseline_from_report(failed)


def test_32_baseline_provenance_is_immutable() -> None:
    baseline = _baseline(_report({"factual_support_rate_micro": 0.9}))
    with pytest.raises(ValidationError):
        baseline.metrics = {}
    with pytest.raises(ValidationError):
        baseline.dataset_fingerprint = "tampered"
    with pytest.raises(ValidationError):
        baseline.evaluator_version = "9.9.9"
    # Unknown fields are rejected outright rather than silently ignored.
    with pytest.raises(ValidationError):
        EvaluationBaseline.model_validate({**baseline.model_dump(), "a_new_field": 1})


# --- 33-34. fail-closed provenance and explicit reasons ------------------------------------------


def test_33_missing_provenance_fails_closed() -> None:
    report = _report({"factual_support_rate_micro": 0.9})
    baseline = _baseline(report, dataset_fingerprint=None)
    with pytest.raises(BaselineMismatchError) as excinfo:
        _compare(report, baseline)
    assert excinfo.value.reason is ComparabilityReason.MISSING_PROVENANCE


def test_34_every_incomparable_result_carries_a_reason() -> None:
    report = _report(
        {
            "factual_support_rate_micro": 0.9,
            "documentation_completeness": NOT_APPLICABLE,
        }
    )
    baseline = _baseline(
        _report({"factual_support_rate_micro": 0.9, "documentation_completeness": 1.0})
    )
    result = _compare(report, baseline)
    assert result.incomparable_metrics
    for item in result.incomparable_metrics:
        assert item.reason in {reason.value for reason in ComparabilityReason}
        assert item.status == "incomparable"


# --- 35-36. no composite, no winner --------------------------------------------------------------


def test_35_36_no_composite_score_and_no_winner() -> None:
    """The result model has no score, no winner, and no ranking field."""

    result = _compare(
        _report({"factual_support_rate_micro": 0.9}),
        _baseline(_report({"factual_support_rate_micro": 0.9})),
    )
    fields = set(type(result).model_fields)
    assert fields.isdisjoint({"score", "winner", "overall_score", "composite_score", "rank"})
    assert fields.isdisjoint({f"rank_{i}" for i in range(10)})
    metric_fields = set(type(result.metrics[0]).model_fields)
    assert metric_fields.isdisjoint({"score", "winner", "rank"})
    # Every metric is reported individually; nothing aggregates them.
    assert isinstance(result.metrics, list)


# --- 38. acceptance vs measurement ------------------------------------------------------------


def test_38_threshold_change_does_not_invalidate_measurement_comparison() -> None:
    """A changed acceptance bound is reported but the metric is still compared."""

    base = _report({"factual_support_rate_micro": 0.9})
    candidate = _report(
        {"factual_support_rate_micro": 0.95},
        metric_configuration={"k": 5, "metrics": {"schema_validity": {"minimum": 0.5}}},
    )
    result = _compare(candidate, _baseline(base))
    assert result.comparability.comparable is True
    assert result.acceptance_changed is True
    assert result.metrics[0].status == "improved"
    assert acceptance_fingerprint(base.metric_configuration) != acceptance_fingerprint(
        candidate.metric_configuration
    )


# --- 40. determinism ----------------------------------------------------------------------------


def test_40_comparison_is_deterministic_across_repeated_execution() -> None:
    report = _report(
        {"factual_support_rate_micro": 0.9, "claim_count_total": 20.0},
        failures=[
            EvaluationFailure(
                case_id="case-1",
                evaluator="e",
                metric="m",
                value=0.0,
                explanation="",
                gating=True,
            )
        ],
    )
    baseline = _baseline(_report({"factual_support_rate_micro": 0.8, "claim_count_total": 13.0}))
    first = _compare(report, baseline).model_dump(mode="json")
    second = _compare(report, baseline).model_dump(mode="json")
    assert first == second


# --- integration -------------------------------------------------------------------------------


def test_end_to_end_regression_against_a_real_deterministic_run(tmp_path: Path) -> None:
    dataset = load_dataset(dataset_path())
    report = EvaluationRunner(
        _CONFIG,
        evaluators_for_suite("all", CapturedRankingSource()),
        manifest_from_settings(Settings(), ranking_source="captured_fixture"),
        suites=["all"],
    ).run(dataset)
    assert report.dataset_fingerprint == dataset_fingerprint(dataset)
    baseline = baseline_from_report(report)
    assert baseline.comparability_fingerprint is not None
    result = _compare(report, baseline)
    assert result.comparability.comparable is True
    assert result.metrics
    assert all(item.status == "unchanged" for item in result.metrics)
    assert result.introduced_failures == []
    assert result.reintroduced_failures == []
    assert result.gating_regressed is False


def test_every_dimension_is_classified() -> None:
    assert set(DIMENSION_CLASSES) == set(
        __import__(
            "app.evaluation.provenance", fromlist=["ProvenanceDimension"]
        ).ProvenanceDimension
    )
    assert any(v is DimensionClass.EXPERIMENTAL for v in DIMENSION_CLASSES.values())
    assert any(v is DimensionClass.MEASUREMENT_DEFINITION for v in DIMENSION_CLASSES.values())


def test_report_schema_stays_backward_compatible() -> None:
    payload = _report({"factual_support_rate_micro": 0.9}).model_dump(mode="json")
    payload.pop("dataset_fingerprint")
    parsed = EvaluationRunReport.model_validate(payload)
    assert parsed.dataset_fingerprint is None
