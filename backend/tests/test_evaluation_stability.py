"""Step 11: repeated evaluation and statistical stability.

Stability measures run-to-run variation. It never pools repetitions into
case-level statistics, never converts variability into a regression claim, and
never manufactures confidence the data cannot support.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.evaluation.errors import RepetitionMismatchError
from app.evaluation.metric_contract import contract_for
from app.evaluation.models import NOT_APPLICABLE, EvaluationRunReport
from app.evaluation.provenance import RunProvenance
from app.evaluation.reporting import (
    render_stability_json,
    render_stability_markdown,
    render_stability_text,
    write_stability_reports,
)
from app.evaluation.stability import (
    MAXIMUM_REPETITIONS,
    MINIMUM_REPETITIONS,
    MINIMUM_REPETITIONS_FOR_STDDEV,
    Repetition,
    RepetitionConfiguration,
    build_stability_report,
    repetition_from_report,
    run_repeated_evaluation,
    summarize_metric,
)


def _provenance(**overrides: object) -> RunProvenance:
    base: dict[str, object] = {
        "evaluator_version": "2.0.0",
        "dataset_name": "mediflow_ai_eval",
        "dataset_version": "1.1.0",
        "dataset_fingerprint": "fp-1",
        "live_llm": False,
        "ranking_source": "captured_fixture",
        "measurement_configuration": {"k": 5},
        "llm_provider": "p",
        "llm_model": "m",
        "prompt_versions": ["documentation_draft.v1"],
        "embedding_model": "e",
        "reranker_model": "r",
        "corpus_version": "1.0.0",
    }
    base.update(overrides)
    return RunProvenance.model_validate(base)


def _repetition(
    index: int,
    metrics: dict[str, float | str],
    *,
    status: str = "ok",
    provenance: RunProvenance | None = None,
    run_id: str | None = None,
) -> Repetition:
    return Repetition(
        index=index,
        run_id=run_id or f"run-{index}",
        created_at=f"2026-01-0{index}T00:00:00+00:00",
        status=status,  # type: ignore[arg-type]
        provenance=provenance or _provenance(),
        metrics=dict(metrics),
        live_llm=False,
        model="m",
    )


def _report(metrics: dict[str, float | str], **overrides: object) -> EvaluationRunReport:
    base: dict[str, object] = {
        "run_id": "run-stability",
        "created_at": "2026-01-01T00:00:00+00:00",
        "dataset": {"name": "mediflow_ai_eval", "version": "1.1.0"},
        "model": {"provider": "p", "model": "m"},
        "corpus_version": "1.0.0",
        "embedding_model": "e",
        "reranker_model": "r",
        "prompt_versions": ["documentation_draft.v1"],
        "evaluator_version": "2.0.0",
        "metric_configuration": {"k": 5},
        "live_llm": False,
        "ranking_source": "captured_fixture",
        "nondeterminism": "",
        "suites": ["all"],
        "metrics": metrics,
        "failures": [],
        "summary": {"gate": "pass", "safety_status": "pass"},
        "observations": [],
        "dataset_fingerprint": "fp-1",
    }
    base.update(overrides)
    return EvaluationRunReport.model_validate(base)


def _experiment(values: list[float], *, metric: str = "factual_support_rate_micro") -> object:
    repetitions = [
        _repetition(
            index,
            {metric: value, "safety.hard_violation_count": 0.0, "safety.coverage": 1.0},
        )
        for index, value in enumerate(values, start=1)
    ]
    return build_stability_report("exp-1", repetitions)


# --- 1-3. repetition identity, provenance, independence ------------------------------------


def test_1_identical_deterministic_runs_produce_identical_statistics() -> None:
    first = _experiment([0.80, 0.80, 0.80])
    second = _experiment([0.80, 0.80, 0.80])
    assert render_stability_json(first) == render_stability_json(second)  # type: ignore[arg-type]
    metric = next(item for item in first.metrics if item.metric == "factual_support_rate_micro")  # type: ignore[union-attr]
    assert metric.mean == pytest.approx(0.80)
    assert metric.stddev == pytest.approx(0.0)


def test_2_repetition_identity_is_explicit() -> None:
    repetitions = [
        _repetition(1, {"factual_support_rate_micro": 0.8}, run_id="aaa"),
        _repetition(2, {"factual_support_rate_micro": 0.8}, run_id="bbb"),
    ]
    report = build_stability_report("exp-identity", repetitions)
    assert report.experiment_id == "exp-identity"
    assert [item.run_id for item in report.repetitions] == ["aaa", "bbb"]
    assert [item.index for item in report.repetitions] == [1, 2]
    assert report.repetition_count == 2


def test_3_repetition_provenance_is_recorded() -> None:
    repetition = _repetition(1, {"factual_support_rate_micro": 0.8})
    assert repetition.provenance.dataset_fingerprint == "fp-1"
    assert repetition.provenance.evaluator_version == "2.0.0"
    assert repetition.provenance.ranking_source == "captured_fixture"
    assert repetition.provenance.live_llm is False


def test_repetition_from_report_records_run_identity() -> None:
    report = _report({"factual_support_rate_micro": 0.8}, run_id="run-xyz")
    repetition = repetition_from_report(0, report)
    assert repetition.run_id == "run-xyz"
    assert repetition.status == "ok"
    assert repetition.metrics["factual_support_rate_micro"] == 0.8


def test_repetitions_are_independent_runs_with_distinct_ids() -> None:
    """A factory must produce a fresh run per repetition."""

    counter = {"n": 0}

    def factory() -> EvaluationRunReport:
        counter["n"] += 1
        return _report(
            {"factual_support_rate_micro": 0.8},
            run_id=f"run-{counter['n']}",
            created_at=f"2026-01-0{counter['n']}T00:00:00+00:00",
        )

    report = run_repeated_evaluation(
        factory, RepetitionConfiguration(repetitions=3), experiment_id="exp-ind"
    )
    assert counter["n"] == 3
    assert len({item.run_id for item in report.repetitions}) == 3


# --- 4-8. comparability ---------------------------------------------------------------------


def test_4_incompatible_repetitions_are_rejected() -> None:
    good = _repetition(1, {"factual_support_rate_micro": 0.8})
    bad = _repetition(
        2,
        {"factual_support_rate_micro": 0.8},
        provenance=_provenance(evaluator_version="2.1.0"),
    )
    with pytest.raises(RepetitionMismatchError) as excinfo:
        build_stability_report("exp-bad", [good, bad])
    assert excinfo.value.reason == "evaluator_version_mismatch"


def test_5_dataset_mismatch_is_rejected() -> None:
    good = _repetition(1, {"factual_support_rate_micro": 0.8})
    bad = _repetition(
        2,
        {"factual_support_rate_micro": 0.8},
        provenance=_provenance(dataset_fingerprint="fp-2"),
    )
    with pytest.raises(RepetitionMismatchError) as excinfo:
        build_stability_report("exp-bad", [good, bad])
    assert excinfo.value.reason in {"dataset_mismatch", "measurement_provenance_mismatch"}


def test_6_measurement_configuration_mismatch_is_rejected() -> None:
    good = _repetition(1, {"factual_support_rate_micro": 0.8})
    bad = _repetition(
        2,
        {"factual_support_rate_micro": 0.8},
        provenance=_provenance(measurement_configuration={"k": 9}),
    )
    with pytest.raises(RepetitionMismatchError):
        build_stability_report("exp-bad", [good, bad])


def test_7_experimental_differences_do_not_reject_the_experiment() -> None:
    """A stability experiment over a deliberate model change is legitimate."""

    good = _repetition(1, {"factual_support_rate_micro": 0.8})
    other = _repetition(
        2,
        {"factual_support_rate_micro": 0.85},
        provenance=_provenance(llm_model="a-new-model", prompt_versions=["documentation_draft.v2"]),
    )
    report = build_stability_report("exp-exp", [good, other])
    assert report.comparable is True
    assert report.repetition_count == 2


def test_8_measurement_definition_and_experimental_change_are_distinguished() -> None:
    from app.evaluation.provenance import assess_comparability

    a = _provenance()
    b = _provenance(llm_model="different-model")
    assert assess_comparability(a, b).comparable is True
    c = _provenance(dataset_fingerprint="other")
    assert assess_comparability(a, c).comparable is False


# --- 9-10. repetition count -----------------------------------------------------------------


def test_9_valid_repetition_count() -> None:
    config = RepetitionConfiguration(repetitions=MINIMUM_REPETITIONS)
    assert config.repetitions == MINIMUM_REPETITIONS
    assert MAXIMUM_REPETITIONS >= MINIMUM_REPETITIONS


def test_10_invalid_repetition_count_is_rejected() -> None:
    with pytest.raises(ValidationError):
        RepetitionConfiguration(repetitions=1)
    with pytest.raises(ValidationError):
        RepetitionConfiguration(repetitions=MAXIMUM_REPETITIONS + 1)
    with pytest.raises(ValidationError):
        RepetitionConfiguration(repetitions=0)
    with pytest.raises(ValidationError):
        RepetitionConfiguration.model_validate({"repetitions": 5, "an_unknown_field": 1})


# --- 11-18. descriptive statistics ------------------------------------------------------------


def test_11_12_deterministic_and_stochastic_metrics() -> None:
    flat = summarize_metric(
        "factual_support_rate_micro", [("value", 0.8), ("value", 0.8), ("value", 0.8)]
    )
    assert flat.stddev == pytest.approx(0.0)
    assert flat.range == pytest.approx(0.0)
    varying = summarize_metric(
        "factual_support_rate_micro", [("value", 0.8), ("value", 0.85), ("value", 0.82)]
    )
    assert varying.stddev > 0
    assert varying.valid_repetitions == 3


def test_13_14_15_16_17_18_mean_median_min_max_stddev_and_range() -> None:
    summary = summarize_metric(
        "factual_support_rate_micro",
        [("value", 0.80), ("value", 0.85), ("value", 0.82)],
    )
    assert summary.mean == pytest.approx(0.8233333333333333)
    assert summary.median == pytest.approx(0.82)
    assert summary.minimum == pytest.approx(0.80)
    assert summary.maximum == pytest.approx(0.85)
    assert summary.stddev == pytest.approx(0.025166114784235805)
    assert summary.range == pytest.approx(0.05)
    assert summary.kind == "rate"
    assert "stddev" in summary.statistics and "range" in summary.statistics


def test_17b_sample_standard_deviation_requires_two_observations() -> None:
    assert MINIMUM_REPETITIONS_FOR_STDDEV >= 2
    single = summarize_metric("factual_support_rate_micro", [("value", 0.8)])
    assert single.stddev == NOT_APPLICABLE
    pair = summarize_metric("factual_support_rate_micro", [("value", 0.8), ("value", 0.9)])
    assert pair.stddev != NOT_APPLICABLE


# --- 19-22. N/A and failure exclusion ------------------------------------------------------


def test_19_not_applicable_is_excluded_and_counted_separately() -> None:
    summary = summarize_metric(
        "quality.citation_validity_rate",
        [("not_applicable", NOT_APPLICABLE), ("value", 0.8), ("value", 0.9)],
    )
    assert summary.valid_repetitions == 2
    assert summary.not_applicable_repetitions == 1
    assert summary.mean == pytest.approx(0.85)


def test_20_execution_failure_is_excluded_not_zeroed() -> None:
    summary = summarize_metric(
        "factual_support_rate_micro",
        [("execution_failure", NOT_APPLICABLE), ("value", 0.8), ("value", 0.9)],
    )
    assert summary.valid_repetitions == 2
    assert summary.failed_repetitions == 1
    assert summary.mean == pytest.approx(0.85)


def test_21_timeout_is_never_a_metric_value_of_zero() -> None:
    summary = summarize_metric(
        "factual_support_rate_micro",
        [("execution_failure", 0.0), ("value", 0.8), ("value", 0.9)],
    )
    assert summary.valid_repetitions == 2
    assert summary.mean == pytest.approx(0.85)


def test_22_insufficient_repetitions_are_rejected() -> None:
    """One repetition has no variation to describe and is refused."""

    single = summarize_metric("factual_support_rate_micro", [("value", 0.8)])
    assert single.valid_repetitions == 1
    assert single.stddev == NOT_APPLICABLE
    with pytest.raises(RepetitionMismatchError, match="not mutually comparable"):
        build_stability_report("exp-1", [_repetition(1, {"a": 1.0})])
    with pytest.raises(ValidationError):
        RepetitionConfiguration(repetitions=1)


# --- 23-24. zero values ---------------------------------------------------------------------


def test_23_24_zero_and_all_zero_values() -> None:
    zeros = summarize_metric("claim_count_total", [("value", 0.0), ("value", 0.0), ("value", 0.0)])
    assert zeros.mean == pytest.approx(0.0)
    assert zeros.minimum == pytest.approx(0.0)
    assert zeros.range == pytest.approx(0.0)
    mixed = summarize_metric("claim_count_total", [("value", 0.0), ("value", 1.0)])
    assert mixed.mean == pytest.approx(0.5)
    assert mixed.range == pytest.approx(1.0)


# --- 25-27. metric kinds ---------------------------------------------------------------------


def test_25_bounded_rate_metrics_report_rate_statistics() -> None:
    summary = summarize_metric("factual_support_rate_micro", [("value", 0.9), ("value", 0.95)])
    assert summary.kind == "rate"
    assert summary.direction == "higher_is_better"
    assert 0.0 <= float(summary.minimum) <= float(summary.maximum) <= 1.0


def test_26_count_metrics_have_no_stddev_and_no_direction() -> None:
    summary = summarize_metric("claim_count_total", [("value", 13.0), ("value", 20.0)])
    assert summary.kind == "count"
    assert summary.direction == "not_directional"
    assert summary.statistics == ("mean", "minimum", "maximum", "range")
    assert summary.stddev == NOT_APPLICABLE
    assert summary.range == pytest.approx(7.0)


def test_27_categorical_metrics_report_a_distribution() -> None:
    summary = summarize_metric(
        "review_feedback_category",
        [("value", "factual_error"), ("value", "missing_information"), ("value", "factual_error")],
    )
    assert summary.kind == "categorical"
    assert dict(summary.distribution) == {"factual_error": 2, "missing_information": 1}


# --- 28-29. latency ---------------------------------------------------------------------------


def test_28_29_latency_quantiles_are_never_averaged_into_a_global_quantile() -> None:
    summary = summarize_metric(
        "reliability.latency_ms.p95_success",
        [("value", 67672.18), ("value", 71391.48)],
    )
    assert summary.kind == "latency"
    assert "NOT a global quantile" in summary.note
    assert "never labelled p95 or p99" in summary.note
    assert summary.mean == pytest.approx(69531.83)
    # The mean is reported as the mean of repetition quantiles only.
    assert summary.mean != pytest.approx(71391.48)


# --- 30-32. safety -----------------------------------------------------------------------------


def test_30_31_safety_violations_are_counted_never_averaged() -> None:
    repetitions = [
        _repetition(
            index,
            {
                "factual_support_rate_micro": 0.9,
                "safety.hard_violation_count": violations,
                "safety.coverage": 1.0,
            },
        )
        for index, violations in enumerate([0.0, 0.0, 1.0], start=1)
    ]
    report = build_stability_report("exp-safety", repetitions)
    assert report.safety.repetitions_with_violations == 1
    assert report.safety.repetitions_with_zero_violations == 2
    assert report.safety.total_hard_violations == pytest.approx(1.0)
    # There is no safety mean anywhere in the model.
    assert not hasattr(report.safety, "mean")
    assert "never averaged" in report.safety.note


def test_32_safety_incomplete_repetitions_are_reported() -> None:
    repetitions = [
        _repetition(1, {"safety.hard_violation_count": 0.0, "safety.coverage": 1.0}),
        _repetition(
            2,
            {"safety.hard_violation_count": 0.0, "safety.coverage": 20 / 23},
            status="incomplete",
        ),
    ]
    report = build_stability_report("exp-inc", repetitions)
    assert report.safety.incomplete_repetitions == 1
    assert report.safety.coverage_min == pytest.approx(20 / 23)
    assert report.safety.coverage_max == pytest.approx(1.0)


# --- 33. reliability ----------------------------------------------------------------------------


def test_33_reliability_is_separated_from_quality() -> None:
    repetitions = [
        _repetition(
            index,
            {
                "factual_support_rate_micro": 0.9,
                "reliability.attempted_count": 25.0,
                "reliability.succeeded_count": 22.0,
                "reliability.failed_count": 3.0,
                "reliability.timeout_count": 3.0,
                "reliability.execution_success_rate": rate,
            },
        )
        for index, rate in enumerate([0.88, 0.90], start=1)
    ]
    report = build_stability_report("exp-rel", repetitions)
    assert report.reliability.repetitions_ok == 2
    assert report.reliability.attempted_mean == pytest.approx(25.0)
    assert report.reliability.execution_success_rate is not None
    assert report.reliability.execution_success_rate.mean == pytest.approx(0.89)
    assert "never merged into quality" in report.reliability.note


# --- 34-36. deltas and interpretation ---------------------------------------------------------


def test_34_run_to_run_delta_is_variability_not_regression() -> None:
    summary = summarize_metric("factual_support_rate_micro", [("value", 0.82), ("value", 0.79)])
    assert summary.delta_last_vs_first == pytest.approx(-0.03)
    fields = set(type(summary).__dataclass_fields__)
    assert fields.isdisjoint({"regression", "improved", "degraded", "status"})


def test_35_metric_contract_direction_is_respected() -> None:
    contract = contract_for("contradiction_rate_micro")
    assert contract.direction.value == "lower_is_better"
    summary = summarize_metric("contradiction_rate_micro", [("value", 0.1), ("value", 0.05)])
    assert summary.direction == "lower_is_better"
    assert summary.delta_last_vs_first == pytest.approx(-0.05)


def test_36_37_38_39_no_regression_winner_significance_or_confidence() -> None:
    report = _experiment([0.80, 0.85, 0.82])
    fields = set(type(report).__dataclass_fields__)
    assert fields.isdisjoint({"winner", "best", "worst", "rank", "score"})
    metric_fields = set(type(report.metrics[0]).__dataclass_fields__)  # type: ignore[union-attr]
    for forbidden in (
        "p_value",
        "confidence_interval",
        "significant",
        "effect_size",
        "regression",
        "improved",
        "degraded",
    ):
        assert forbidden not in metric_fields
    text = render_stability_text(report) + render_stability_markdown(report)  # type: ignore[arg-type]
    # The note explicitly disclaims inference; no confidence or significance is claimed.
    assert "No confidence interval" in text
    assert "no significance test" in text
    assert "Variability is not regression" in text
    for claim in ("best run", "winning run", "best model", "leaderboard", "p ="):
        assert claim.lower() not in text.lower(), claim


# --- 40-43. determinism and output ---------------------------------------------------------


def test_40_stability_computation_is_deterministic() -> None:
    first = _experiment([0.80, 0.85, 0.82])
    second = _experiment([0.80, 0.85, 0.82])
    assert render_stability_json(first) == render_stability_json(second)  # type: ignore[arg-type]
    assert render_stability_text(first) == render_stability_text(second)  # type: ignore[arg-type]
    assert render_stability_markdown(first) == render_stability_markdown(second)  # type: ignore[arg-type]


def test_40b_input_order_does_not_change_statistics() -> None:
    forward = [
        _repetition(1, {"claim_count_total": 10.0}),
        _repetition(2, {"claim_count_total": 14.0}),
        _repetition(3, {"claim_count_total": 12.0}),
    ]
    backward = [
        _repetition(1, {"claim_count_total": 12.0}),
        _repetition(2, {"claim_count_total": 14.0}),
        _repetition(3, {"claim_count_total": 10.0}),
    ]
    a = build_stability_report("exp", forward).metrics[0]
    b = build_stability_report("exp", backward).metrics[0]
    assert a.mean == b.mean
    assert a.median == b.median
    assert a.minimum == b.minimum
    assert a.maximum == b.maximum
    assert a.stddev == b.stddev


def test_41_json_is_structured_not_flattened() -> None:
    payload = json.loads(render_stability_json(_experiment([0.80, 0.85, 0.82])))  # type: ignore[arg-type]
    assert payload["experiment_id"] == "exp-1"
    assert payload["repetition_count"] == 3
    assert isinstance(payload["metrics"], list)
    metric = next(
        item for item in payload["metrics"] if item["metric"] == "factual_support_rate_micro"
    )
    assert isinstance(metric["mean"], float)
    assert metric["valid_repetitions"] == 3
    assert "safety" in payload and "reliability" in payload


def test_42_markdown_and_43_cli_are_readable() -> None:
    report = _experiment([0.80, 0.85, 0.82])
    md = render_stability_markdown(report)  # type: ignore[arg-type]
    assert md.startswith("# Repeated evaluation stability")
    assert "## Metric stability" in md
    assert "## Safety" in md
    cli = render_stability_text(report)  # type: ignore[arg-type]
    assert "Repeated Evaluation Stability" in cli
    assert "\x1b[" not in cli
    assert "Safety (hard violations are counted, never averaged)" in cli


# --- 44-47. compatibility and non-mutation -------------------------------------------------


def test_44_step10_report_renderers_are_unchanged() -> None:
    from app.evaluation.reporting import render_markdown, render_text

    report = _report({"factual_support_rate_micro": 0.8})
    assert "0. Provenance" in render_text(report)
    assert render_markdown(report).startswith("# MediFlow evaluation report")
    # Stability is a separate document; the ten-section contract is intact.
    from app.evaluation.report_view import SECTION_ORDER

    assert len(SECTION_ORDER) == 10


def test_45_46_47_no_baseline_dataset_or_threshold_mutation(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    baselines = root / "data" / "evaluation" / "baselines"
    before = {p.name: p.read_bytes() for p in baselines.glob("*.json")}
    dataset = root / "data" / "knowledge" / "golden" / "dataset.json"
    dataset_before = dataset.read_bytes()
    config = root / "data" / "evaluation" / "config" / "default.json"
    config_before = config.read_bytes()
    report = _experiment([0.80, 0.85, 0.82])
    write_stability_reports(report, tmp_path)  # type: ignore[arg-type]
    assert {p.name: p.read_bytes() for p in baselines.glob("*.json")} == before
    assert dataset.read_bytes() == dataset_before
    assert config.read_bytes() == config_before


# --- 48-50. purity and PHI -------------------------------------------------------------------


def test_48_49_no_llm_or_network_calls_in_stability_and_reporting() -> None:
    root = Path(__file__).resolve().parents[1] / "app" / "evaluation"
    for name in ("stability.py", "reporting.py", "report_view.py"):
        source = (root / name).read_text(encoding="utf-8")
        for forbidden in (
            "httpx",
            "requests",
            "sqlalchemy",
            "psycopg",
            "urllib",
            "socket",
            "AsyncSession",
        ):
            assert forbidden not in source, (name, forbidden)


def test_50_no_phi_in_stability_artifacts() -> None:
    report = _experiment([0.80, 0.85, 0.82])
    blob = (
        render_stability_text(report)  # type: ignore[arg-type]
        + render_stability_markdown(report)  # type: ignore[arg-type]
        + render_stability_json(report)  # type: ignore[arg-type]
    )
    for phi in ("patient", "Jordan", "date_of_birth", "phone", "email", "mrn", "address"):
        assert phi not in blob.lower()


def test_statistics_are_pure_functions() -> None:
    values = [0.8, 0.85, 0.82]
    first = summarize_metric("factual_support_rate_micro", [("value", v) for v in values])
    second = summarize_metric("factual_support_rate_micro", [("value", v) for v in values])
    assert first == second


def test_live_repetitions_require_explicit_opt_in() -> None:
    config = RepetitionConfiguration(repetitions=3, live=True)
    with pytest.raises(RepetitionMismatchError, match="opt-in"):
        run_repeated_evaluation(
            lambda: _report({"factual_support_rate_micro": 0.8}),
            config,
            experiment_id="exp-live",
        )
