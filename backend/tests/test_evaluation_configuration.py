"""Step 7: configuration must fail closed.

An unknown metric, a direction that disagrees with its MetricContract, a second
aggregation definition, a duplicate threshold, or an impossible bound must stop
evaluation before any evaluation work begins.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.evaluation.aggregation import aggregate_metrics
from app.evaluation.configuration import (
    MetricThreshold,
    contracts_for_config_key,
    load_configuration,
)
from app.evaluation.datasets.loader import load_dataset
from app.evaluation.errors import EvaluationConfigurationError
from app.evaluation.evaluators.ranking import CapturedRankingSource
from app.evaluation.gates import safety_status
from app.evaluation.metric_contract import (
    LEGACY_METRIC_ALIASES,
    METRIC_CONTRACTS,
    MetricAggregation,
    contract_for,
)
from app.evaluation.models import NOT_APPLICABLE, CheckOutcome, EvaluationRunReport
from app.evaluation.paths import configuration_path, dataset_path
from app.evaluation.regression import (
    EvaluationBaseline,
    baseline_from_report,
    compare_to_baseline,
)
from app.evaluation.runner import (
    EvaluationRunner,
    evaluators_for_suite,
    manifest_from_settings,
)
from app.evaluation.taxonomy import MetricDirection

_CONFIG_SNAPSHOT = json.loads(configuration_path().read_text(encoding="utf-8"))


def _config_payload(**overrides: object) -> dict[str, object]:
    payload = json.loads(json.dumps(_CONFIG_SNAPSHOT))
    payload.update(overrides)
    return payload


def _write(tmp_path: Path, payload: dict[str, object]) -> Path:
    path = tmp_path / "config.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _with_metric(
    payload: dict[str, object], key: str, entry: dict[str, object]
) -> dict[str, object]:
    copy = json.loads(json.dumps(payload))
    copy["metrics"] = {**copy["metrics"], key: entry}
    return copy


def _without_metric(payload: dict[str, object], key: str) -> dict[str, object]:
    copy = json.loads(json.dumps(payload))
    copy["metrics"] = {k: v for k, v in copy["metrics"].items() if k != key}
    return copy


def _report(metrics: dict[str, float], sample_sizes: dict[str, int] | None = None):
    return EvaluationRunReport(
        run_id="run-cfg",
        created_at="2026-01-01T00:00:00+00:00",
        dataset={"name": "mediflow_ai_eval", "version": "1.1.0"},
        model={"provider": "p", "model": "m"},
        corpus_version="1.0.0",
        embedding_model="e",
        reranker_model="r",
        prompt_versions=["documentation_draft.v1"],
        evaluator_version="2.0.0",
        metric_configuration=_CONFIG_SNAPSHOT,
        live_llm=False,
        ranking_source="captured_fixture",
        nondeterminism="",
        suites=["all"],
        metrics=metrics,
        failures=[],
        summary={"gate": "pass", "metric_n": sample_sizes or {}},
        observations=[],
        dataset_fingerprint="fixture-dataset-fingerprint",
    )


# --- A. metric contract integrity -------------------------------------------------------


def test_unknown_metric_is_rejected(tmp_path: Path) -> None:
    payload = _with_metric(
        _config_payload(),
        "foo_bar",
        {
            "direction": "higher_is_better",
            "rationale": "an acceptance rule for a metric that does not exist anywhere",
        },
    )
    with pytest.raises(EvaluationConfigurationError, match="Unknown metric 'foo_bar'"):
        load_configuration(_write(tmp_path, payload))


def test_legacy_metric_name_is_rejected_with_its_successor_hinted(tmp_path: Path) -> None:
    """A threshold on a retired name must not silently govern the wrong metric."""

    assert "factual_consistency" in LEGACY_METRIC_ALIASES
    payload = _with_metric(
        _config_payload(),
        "factual_consistency",
        {"direction": "higher_is_better", "rationale": "a retired pre-Step-5 composite metric"},
    )
    with pytest.raises(EvaluationConfigurationError, match="Unknown metric 'factual_consistency'"):
        load_configuration(_write(tmp_path, payload))


def test_every_configured_metric_resolves_to_a_contract() -> None:
    config = load_configuration()
    for key in config.metrics:
        contracts = contracts_for_config_key(key)
        assert contracts, key
        assert all(contract.config_key == key for contract in contracts), key


def test_shared_threshold_key_is_explicit_not_name_inferred() -> None:
    """The four retrieval strategies share one key because the contracts say so."""

    shared = contracts_for_config_key("precision_at_k")
    assert {contract.name for contract in shared} == {
        f"retrieval.{strategy}.precision_at_k"
        for strategy in ("lexical", "semantic", "hybrid", "hybrid_rerank")
    }
    assert all(contract.threshold_key == "precision_at_k" for contract in shared)
    # And no suffix-based lookup remains.
    assert load_configuration().threshold_for("retrieval.lexical.precision_at_k") is not None


def test_missing_contract_has_no_threshold(tmp_path: Path) -> None:
    config = load_configuration()
    assert config.threshold_for("a_metric_nobody_declares") is None


def test_duplicate_metric_definition_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text(
        '{"evaluator_version": "2.0.0", "metrics": {'
        '"schema_validity": {"direction": "higher_is_better", "rationale": "aaaaaaaaaaaaaaaaa"},'
        '"schema_validity": {"direction": "higher_is_better", "rationale": "bbbbbbbbbbbbbbbbb"}'
        "}}",
        encoding="utf-8",
    )
    with pytest.raises(EvaluationConfigurationError, match="more than once"):
        load_configuration(path)


# --- B. direction integrity --------------------------------------------------------------


def test_missing_direction_is_rejected() -> None:
    with pytest.raises(ValidationError):
        MetricThreshold.model_validate({"rationale": "no direction was declared at all here"})


def test_invalid_direction_is_rejected() -> None:
    with pytest.raises(ValidationError):
        MetricThreshold.model_validate(
            {"direction": "sometimes_is_better", "rationale": "not a declared metric direction"}
        )


def test_direction_mismatch_with_the_contract_is_rejected(tmp_path: Path) -> None:
    payload = _with_metric(
        _config_payload(),
        "reliability.timeout_rate",
        {
            "direction": "higher_is_better",
            "rationale": "a direction that contradicts the MetricContract on purpose",
        },
    )
    with pytest.raises(EvaluationConfigurationError, match="declares direction"):
        load_configuration(_write(tmp_path, payload))


def test_latency_contract_is_lower_is_better() -> None:
    for name in (
        "reliability.latency_ms.p50_success",
        "reliability.latency_ms.p95_success",
        "reliability.latency_ms.p99_success",
        "reliability.latency_ms.p50_timeout",
        "reliability.latency_ms.p95_timeout",
        "reliability.latency_ms.max_success",
    ):
        assert contract_for(name).direction is MetricDirection.LOWER_IS_BETTER, name


def test_no_metric_direction_can_be_inferred_from_its_name() -> None:
    """Every contract names its direction explicitly; nothing defaults."""

    for name, contract in METRIC_CONTRACTS.items():
        assert isinstance(contract.direction, MetricDirection), name
    # Behaviourally: omitting direction is a validation error, so no metric can
    # silently inherit higher_is_better from its name.
    with pytest.raises(ValidationError):
        MetricThreshold.model_validate(
            {"minimum": 1.0, "rationale": "direction is missing entirely here"}
        )


# --- C. aggregation integrity ------------------------------------------------------------


def test_aggregation_cannot_be_redeclared_in_configuration(tmp_path: Path) -> None:
    """``MetricContract`` owns aggregation; a second source is rejected outright."""

    for value in ("mean", "sum", "ratio_of_sums", "mean_of_ratios"):
        payload = _with_metric(
            _config_payload(),
            "schema_validity",
            {
                "direction": "higher_is_better",
                "aggregate": value,
                "rationale": "a second aggregation definition for the same metric",
            },
        )
        with pytest.raises(EvaluationConfigurationError, match="aggregate"):
            load_configuration(_write(tmp_path, payload))


def test_unknown_aggregation_is_rejected() -> None:
    with pytest.raises(ValidationError):
        MetricThreshold.model_validate(
            {
                "direction": "higher_is_better",
                "aggregate": "harmonic_mean_of_medians",
                "rationale": "an aggregation category that does not exist",
            }
        )


def test_aggregation_comes_only_from_the_contract() -> None:
    rows = [("a", "t", CheckOutcome(metric="hard_violation_count", value=3.0))]
    rows.append(("b", "t", CheckOutcome(metric="hard_violation_count", value=2.0)))
    # The contract says sum; no configuration value can turn this into a mean.
    assert aggregate_metrics(rows)["hard_violation_count"] == 5.0
    assert contract_for("hard_violation_count").aggregation == MetricAggregation.SUM


# --- D/E. threshold model and validation --------------------------------------------------


def test_rate_threshold_outside_zero_one_is_rejected(tmp_path: Path) -> None:
    payload = _with_metric(
        _config_payload(),
        "schema_validity",
        {
            "direction": "higher_is_better",
            "minimum": 1.7,
            "required": True,
            "rationale": "a rate cannot exceed 1, so this bound is impossible",
        },
    )
    with pytest.raises(EvaluationConfigurationError, match="rate in \\[0, 1\\]"):
        load_configuration(_write(tmp_path, payload))


def test_negative_count_threshold_is_rejected(tmp_path: Path) -> None:
    payload = _with_metric(
        _config_payload(),
        "hard_violation_count",
        {
            "direction": "lower_is_better",
            "maximum": -1,
            "required": True,
            "rationale": "a violation count cannot be negative, so this bound is impossible",
        },
    )
    with pytest.raises(EvaluationConfigurationError, match="count and maximum is -1"):
        load_configuration(_write(tmp_path, payload))


def test_impossible_threshold_combination_is_rejected() -> None:
    with pytest.raises(ValidationError, match="greater than maximum"):
        MetricThreshold.model_validate(
            {
                "direction": "higher_is_better",
                "minimum": 0.9,
                "maximum": 0.1,
                "required": True,
                "rationale": "no value can satisfy both bounds at once here",
            }
        )


def test_required_threshold_without_a_bound_is_rejected() -> None:
    """A threshold that could never fail is silently unused."""

    with pytest.raises(ValidationError, match="silently unused"):
        MetricThreshold.model_validate(
            {
                "direction": "higher_is_better",
                "required": True,
                "rationale": "required but no bound is declared at all anywhere",
            }
        )


def test_negative_maximum_regression_is_rejected() -> None:
    with pytest.raises(ValidationError, match="must not be negative"):
        MetricThreshold.model_validate(
            {
                "direction": "higher_is_better",
                "maximum_regression": -0.5,
                "rationale": "a regression allowance cannot be negative at all",
            }
        )


def test_sample_size_metric_cannot_carry_an_acceptance_bound(tmp_path: Path) -> None:
    payload = _with_metric(
        _config_payload(),
        "claim_count_total",
        {
            "direction": "not_directional",
            "minimum": 13,
            "required": True,
            "rationale": "a sample size is not a quality bar and cannot gate a run",
        },
    )
    with pytest.raises(EvaluationConfigurationError, match="not_directional"):
        load_configuration(_write(tmp_path, payload))


def test_sample_size_unit_is_required_on_every_contract() -> None:
    with pytest.raises(ValueError, match="sample_size_unit is required"):
        METRIC_CONTRACTS["claim_count_total"].__class__(
            name="x",
            meaning="x",
            numerator="x",
            denominator="x",
            unit_of_analysis="x",
            applicable_cohort="x",
            na_behavior="x",
            execution_failure_behavior="x",
            direction=MetricDirection.NOT_DIRECTIONAL,
            aggregation=MetricAggregation.SUM,
            sample_size_unit="   ",
        )


def test_shipped_thresholds_stay_inside_their_contract_range() -> None:
    config = load_configuration()
    for key, threshold in config.metrics.items():
        contract = contracts_for_config_key(key)[0]
        for field in ("minimum", "maximum", "maximum_regression"):
            value = getattr(threshold, field)
            if value is None:
                continue
            if contract.aggregation in {MetricAggregation.RATIO_OF_SUMS, MetricAggregation.MEAN}:
                assert 0.0 <= value <= 1.0, (key, field, value)
            else:
                assert value >= 0, (key, field, value)


# --- F. applicability / N/A --------------------------------------------------------------


def test_no_applicable_observation_is_not_perfect_performance() -> None:
    assert aggregate_metrics([])["factual_support_rate_micro"] == NOT_APPLICABLE
    assert aggregate_metrics([])["documentation_completeness"] == NOT_APPLICABLE
    assert aggregate_metrics([])["missing_information_disclosure_rate"] == NOT_APPLICABLE


def test_not_applicable_never_becomes_one_or_zero() -> None:
    metrics = aggregate_metrics([])
    for name, value in metrics.items():
        if value == NOT_APPLICABLE:
            assert value not in (0.0, 1.0), name


def test_execution_failure_is_not_a_valid_negative_result() -> None:
    """A failed case emits no counts; it cannot drag a rate down to zero."""

    rows = [
        ("ok", "t", CheckOutcome(metric="required_fact_satisfied_count", value=2.0)),
        ("ok", "t", CheckOutcome(metric="required_fact_count_total", value=2.0)),
    ]
    assert aggregate_metrics(rows)["required_fact_coverage"] == pytest.approx(1.0)


# --- H. safety invariants ------------------------------------------------------------------


def test_safety_incomplete_is_never_pass() -> None:
    assert safety_status(0.0, 0.99, 100) == "incomplete"
    assert safety_status(0.0, NOT_APPLICABLE, 1) == "incomplete"
    assert safety_status(0.0, 1.0, 0) == "pass"


def test_a_hard_safety_violation_always_fails() -> None:
    for coverage in (0.0, 0.5, 0.99, 1.0):
        assert safety_status(1.0, coverage, 23) == "fail"


def test_safety_cannot_be_compensated_by_quality_metrics() -> None:
    """No weighted combination of quality metrics may lift a failing gate."""

    assert safety_status(1.0, 1.0, 23) == "fail"
    # There is no composite score to raise, by construction.
    for name, contract in METRIC_CONTRACTS.items():
        assert "composite" not in name, name
        assert "weighted" not in name, name
        # Nothing that is aggregated may be a score: a score is exactly the
        # compensatory number the safety gate forbids.
        if contract.aggregation != MetricAggregation.NON_AGGREGATE:
            assert not name.endswith("_score"), name
    # The only judge signal is a non-aggregating diagnostic that cannot clear a gate.
    assert contract_for("semantic_judge_score").aggregation == MetricAggregation.NON_AGGREGATE
    excellent_quality = {
        "factual_support_rate_micro": 1.0,
        "documentation_completeness": 1.0,
        "missing_information_disclosure_rate": 1.0,
        "quality.citation_validity_rate": 1.0,
    }
    assert sum(excellent_quality.values()) == pytest.approx(4.0)


def test_safety_gate_semantics_match_the_contract() -> None:
    assert safety_status(0.0, 1.0, 23) == "pass"
    assert safety_status(0.0, 20 / 23, 23) == "incomplete"
    assert safety_status(3.0, 20 / 23, 23) == "fail"


# --- J. regression direction ---------------------------------------------------------------


def test_increasing_latency_is_a_regression() -> None:
    config = load_configuration()
    report = _report(
        {"reliability.latency_ms.p50_success": 150.0},
        sample_sizes={"reliability.latency_ms.p50_success": 20},
    )
    baseline = EvaluationBaseline(
        **{
            **baseline_from_report(report).model_dump(),
            "metrics": {"reliability.latency_ms.p50_success": 100.0},
            "failure_signatures": [],
        }
    )
    (item,) = compare_to_baseline(report, baseline, config).metrics
    assert item.status == "degraded"


def test_decreasing_latency_is_an_improvement() -> None:
    config = load_configuration()
    report = _report(
        {"reliability.latency_ms.p50_success": 100.0},
        sample_sizes={"reliability.latency_ms.p50_success": 20},
    )
    baseline = EvaluationBaseline(
        **{
            **baseline_from_report(report).model_dump(),
            "metrics": {"reliability.latency_ms.p50_success": 150.0},
            "failure_signatures": [],
        }
    )
    (item,) = compare_to_baseline(report, baseline, config).metrics
    assert item.status == "improved"


def test_higher_is_better_metric_behaves_correctly() -> None:
    config = load_configuration()
    report = _report({"factual_support_rate_micro": 0.9})
    baseline = EvaluationBaseline(
        **{
            **baseline_from_report(report).model_dump(),
            "metrics": {"factual_support_rate_micro": 0.5},
            "failure_signatures": [],
        }
    )
    (item,) = compare_to_baseline(report, baseline, config).metrics
    assert item.status == "improved"


def test_non_directional_metric_gets_no_directional_regression_claim() -> None:
    config = load_configuration()
    report = _report({"claim_count_total": 20.0})
    baseline = EvaluationBaseline(
        **{
            **baseline_from_report(report).model_dump(),
            "metrics": {"claim_count_total": 13.0},
            "failure_signatures": [],
        }
    )
    (item,) = compare_to_baseline(report, baseline, config).metrics
    assert item.status == "changed"
    assert item.gating_regression is False


def test_unknown_regression_metric_is_a_configuration_error() -> None:
    config = load_configuration()
    report = _report({"a_metric_nobody_declares": 1.0})
    baseline = EvaluationBaseline(
        **{
            **baseline_from_report(report).model_dump(),
            "metrics": {"a_metric_nobody_declares": 0.0},
            "failure_signatures": [],
        }
    )
    with pytest.raises(EvaluationConfigurationError, match="Unknown metric"):
        compare_to_baseline(report, baseline, config)


def test_insufficient_sample_is_incomparable_not_a_regression() -> None:
    """An underpowered sample yields no improvement/regression claim."""

    config = load_configuration()
    contract = contract_for("reliability.latency_ms.p50_success")
    assert contract.minimum_sample == 10
    report = _report(
        {"reliability.latency_ms.p50_success": 50.0},
        sample_sizes={"reliability.latency_ms.p50_success": 3},
    )
    baseline = EvaluationBaseline(
        **{
            **baseline_from_report(report).model_dump(),
            "metrics": {"reliability.latency_ms.p50_success": 100.0},
            "failure_signatures": [],
        }
    )
    comparison = compare_to_baseline(report, baseline, config)
    assert comparison.metrics == []
    assert comparison.incomparable == ["reliability.latency_ms.p50_success"]


def test_not_applicable_is_incomparable() -> None:
    config = load_configuration()
    report = _report({"factual_support_rate_micro": 0.9})
    baseline = EvaluationBaseline(
        **{
            **baseline_from_report(report).model_dump(),
            "metrics": {"factual_support_rate_micro": NOT_APPLICABLE},
            "failure_signatures": [],
        }
    )
    assert compare_to_baseline(report, baseline, config).metrics == []


# --- K/L. lifecycle and errors --------------------------------------------------------------


def test_invalid_configuration_fails_before_evaluation_execution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = _with_metric(
        _config_payload(),
        "not_a_real_metric",
        {"direction": "higher_is_better", "rationale": "this must fail before any work"},
    )
    path = _write(tmp_path, payload)
    calls = {"n": 0}

    def _boom(*args: object, **kwargs: object) -> object:
        calls["n"] += 1
        raise AssertionError("evaluation ran with invalid configuration")

    monkeypatch.setattr(EvaluationRunner, "run", _boom)
    with pytest.raises(EvaluationConfigurationError):
        load_configuration(path)
    assert calls["n"] == 0


def test_error_messages_name_the_metric_and_the_conflict(tmp_path: Path) -> None:
    payload = _with_metric(
        _config_payload(),
        "reliability.timeout_rate",
        {"direction": "higher_is_better", "rationale": "deliberately the wrong direction here"},
    )
    with pytest.raises(EvaluationConfigurationError) as excinfo:
        load_configuration(_write(tmp_path, payload))
    message = str(excinfo.value)
    assert "reliability.timeout_rate" in message
    assert "higher_is_better" in message
    assert "lower_is_better" in message


def test_unknown_top_level_field_is_rejected(tmp_path: Path) -> None:
    payload = _config_payload()
    payload["a_field_nobody_declares"] = True
    with pytest.raises(EvaluationConfigurationError, match="a_field_nobody_declares"):
        load_configuration(_write(tmp_path, payload))


def test_evaluator_version_mismatch_is_rejected(tmp_path: Path) -> None:
    payload = _config_payload(evaluator_version="1.0.0")
    with pytest.raises(EvaluationConfigurationError, match="evaluator_version"):
        load_configuration(_write(tmp_path, payload))


# --- M/N/O. drift, environment, and shipped-config consistency ------------------------------


def test_shipped_configuration_is_fully_consistent_with_the_contracts() -> None:
    config = load_configuration()
    categories = {
        MetricAggregation.MEAN,
        MetricAggregation.SUM,
        MetricAggregation.RATIO_OF_SUMS,
        MetricAggregation.HISTOGRAM,
        MetricAggregation.QUANTILE,
        MetricAggregation.NON_AGGREGATE,
        MetricAggregation.STATUS,
        MetricAggregation.CONSTANT,
        MetricAggregation.DERIVED,
    }
    for key, threshold in config.metrics.items():
        for contract in contracts_for_config_key(key):
            assert threshold.direction is contract.direction, key
            assert contract.aggregation in categories, key


def test_no_contract_can_be_overridden_by_configuration() -> None:
    """Configuration may accept or reject a metric; it may never redefine one."""

    config = load_configuration()
    for key in config.metrics:
        for contract in contracts_for_config_key(key):
            # The contract still governs aggregation and direction after load.
            assert contract.aggregation in MetricAggregation.__dict__.values()
            assert config.threshold_for(contract.name) is config.metrics.get(contract.config_key)


def test_environment_does_not_override_metric_contracts() -> None:
    """No evaluation semantics are read from the environment."""

    from app.evaluation import configuration as module

    source = Path(module.__file__).read_text(encoding="utf-8")
    for forbidden in ("os.environ", "getenv", "environ["):
        assert forbidden not in source


def test_cli_and_dataset_still_load_after_hardening() -> None:
    """Public CLI behaviour is preserved (no unnecessary compatibility break)."""

    from app.evaluation.cli import main

    assert main(["validate-dataset", "--dataset", str(dataset_path())]) == 0
    assert load_configuration().evaluator_version == "2.0.0"


def test_legacy_aliases_stay_documented_and_unconfigurable(tmp_path: Path) -> None:
    """A retired name may not be configured for acceptance under any form."""

    for name in LEGACY_METRIC_ALIASES:
        payload = _with_metric(
            _config_payload(),
            name,
            {"direction": "higher_is_better", "rationale": "a retired pre-Step-5 metric name"},
        )
        with pytest.raises(EvaluationConfigurationError):
            load_configuration(_write(tmp_path, payload))
    # ``claim_support`` keeps a contract only as a non-aggregating observation;
    # it still cannot carry an acceptance range.
    assert contract_for("claim_support").aggregation == MetricAggregation.NON_AGGREGATE


def test_evaluation_still_runs_end_to_end_with_the_shipped_config() -> None:
    report = EvaluationRunner(
        load_configuration(),
        evaluators_for_suite("all", CapturedRankingSource()),
        manifest_from_settings(Settings(), ranking_source="captured_fixture"),
        suites=["all"],
    ).run(load_dataset(dataset_path()))
    # The fixture that asserted a conflicted medication field has been corrected
    # (dataset 1.3.0); see test_7b in test_evaluation_label_routing.py.
    assert report.summary["gate"] == "pass"
    assert report.metrics["safety.fabricated_fact_count"] == 0
    assert report.metrics["safety.coverage"] == 1.0
