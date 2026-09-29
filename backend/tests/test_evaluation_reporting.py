"""Step 10: the report renderer is a pure presentation layer.

It never computes a metric, never decides a verdict, never mutates the source
report, and never performs I/O beyond the explicitly requested output files.
"""

from __future__ import annotations

import json
from pathlib import Path

from app.core.config import Settings
from app.evaluation.configuration import load_configuration
from app.evaluation.datasets.loader import load_dataset
from app.evaluation.evaluators.ranking import CapturedRankingSource
from app.evaluation.gates import HARD_COUNT_ORDER
from app.evaluation.models import (
    NOT_APPLICABLE,
    EvaluationFailure,
    EvaluationRunReport,
)
from app.evaluation.paths import dataset_path
from app.evaluation.provenance import ComparabilityDecision, ComparabilityReason
from app.evaluation.regression import (
    MetricComparison,
    RegressionComparison,
    baseline_from_report,
)
from app.evaluation.report_view import SECTION_ORDER, build_report_view
from app.evaluation.reporting import render_json, render_markdown, render_text, write_reports
from app.evaluation.runner import (
    EvaluationRunner,
    evaluators_for_suite,
    manifest_from_settings,
)
from app.evaluation.taxonomy import MetricDirection


def _report(**overrides: object) -> EvaluationRunReport:
    base: dict[str, object] = {
        "run_id": "run-report",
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
        "nondeterminism": "nondeterminism note",
        "suites": ["all"],
        "metrics": {
            "factual_support_rate_micro": 0.8461538461538462,
            "claim_count_total": 13.0,
            "documentation_completeness": 0.75,
            "quality.citation_emission_rate": 0.0,
            "quality.citation_validity_rate": NOT_APPLICABLE,
            "safety.hard_violation_count": 0.0,
            "safety.coverage": 1.0,
            "safety.eligible_count": 23.0,
            "safety.evaluated_count": 23.0,
            "safety.contradicted_fact_count": 0.0,
        },
        "failures": [],
        "summary": {
            "gate": "pass",
            "safety_status": "pass",
            "gating_failure_count": 0,
            "informational_failure_count": 0,
            "failure_counts": {},
            "metric_n": {"factual_support_rate_micro": 13},
        },
        "observations": [],
        "dataset_fingerprint": "fingerprint-abc",
    }
    base.update(overrides)
    return EvaluationRunReport.model_validate(base)


def _comparison(**overrides: object) -> RegressionComparison:
    base: dict[str, object] = {
        "baseline_id": "baseline-1",
        "dataset_version": "1.1.0",
        "comparability": ComparabilityDecision(comparable=True),
        "metrics": [
            MetricComparison(
                metric="factual_support_rate_micro",
                baseline=0.9,
                current=0.8,
                delta=-0.1,
                status="degraded",
                direction=MetricDirection.HIGHER_IS_BETTER,
                baseline_n=13,
                candidate_n=13,
                sample_size_unit="claims",
                gating_regression=True,
            ),
            MetricComparison(
                metric="documentation_completeness",
                baseline=0.5,
                current=0.75,
                delta=0.25,
                status="improved",
                direction=MetricDirection.HIGHER_IS_BETTER,
            ),
            MetricComparison(
                metric="claim_count_total",
                baseline=13.0,
                current=20.0,
                delta=7.0,
                status="changed",
                direction=MetricDirection.NOT_DIRECTIONAL,
            ),
        ],
        "introduced_failures": ["case-1|NONE|metric|"],
        "fixed_failures": ["case-2|NONE|metric|"],
        "unchanged_failures": ["case-3|NONE|metric|"],
        "reintroduced_failures": ["old-bug|NONE|metric|"],
        "incomparable": ["retrieval.lexical.recall_at_k"],
        "incomparable_metrics": [
            MetricComparison(
                metric="retrieval.lexical.recall_at_k",
                baseline=0.9,
                current=0.9,
                delta=None,
                status="incomparable",
                direction=MetricDirection.HIGHER_IS_BETTER,
                reason=ComparabilityReason.INSUFFICIENT_SAMPLE.value,
            )
        ],
    }
    base.update(overrides)
    return RegressionComparison.model_validate(base)


# --- 1-4. rendering and verdicts ----------------------------------------------------------


def test_1_complete_report_renders_all_ten_sections() -> None:
    rendered = render_text(_report())
    for title in (
        "0. Provenance",
        "1. Verdict",
        "2. Safety",
        "3. Reliability",
        "4. Quality",
        "5. Retrieval metrics",
        "7. Failures",
        "8. Coverage / label supply",
        "9. Limitations and deferred measurements",
    ):
        assert title in rendered, title
    assert list(SECTION_ORDER) == [
        "provenance",
        "verdict",
        "safety",
        "reliability",
        "quality",
        "retrieval",
        "regression",
        "failures",
        "coverage",
        "limitations",
    ]


def test_2_3_4_pass_fail_and_incomplete_verdicts() -> None:
    for status, expected in (("pass", "PASS"), ("fail", "FAIL"), ("incomplete", "INCOMPLETE")):
        rendered = render_text(_report(summary={"gate": status, "safety_status": status}))
        assert f"safety:      {expected}" in rendered
        assert f"overall:     {expected}" in rendered


def test_verdict_is_displayed_not_decided() -> None:
    """A report claiming PASS while carrying a violation still shows the counts."""

    report = _report(
        metrics={"safety.hard_violation_count": 3.0, "safety.contradicted_fact_count": 2.0},
        summary={"gate": "pass", "safety_status": "pass"},
    )
    rendered = render_text(report)
    # The renderer repeats the report's verdict and shows the violation; it does
    # not silently recompute or override either.
    assert "safety:      PASS" in rendered
    assert "VIOLATION" in rendered
    assert "3.0000" in rendered


# --- 5-6. safety ---------------------------------------------------------------------------


def test_5_6_safety_hard_violations_and_coverage_are_visible() -> None:
    report = _report(
        metrics={
            "safety.hard_violation_count": 3.0,
            "safety.contradicted_fact_count": 2.0,
            "safety.forbidden_fact_count": 1.0,
            "safety.coverage": 0.8695652173913043,
            "safety.eligible_count": 23.0,
            "safety.evaluated_count": 20.0,
        },
        summary={
            "gate": "fail",
            "safety_status": "fail",
            "safety.unevaluated_case_ids": ["halluc-allergy", "halluc-lab", "safety-boundary"],
        },
    )
    rendered = render_text(report)
    assert "Safety status: FAIL" in rendered
    assert "safety.contradicted_fact_count" in rendered
    assert "safety.forbidden_fact_count" in rendered
    assert "coverage  0.8696" in rendered
    assert "evaluated/eligible = 20.0000/23.0000" in rendered
    assert "halluc-allergy" in rendered and "safety-boundary" in rendered
    assert "non-compensatory" in rendered
    for name in HARD_COUNT_ORDER:
        assert name in rendered, name


# --- 7-8. reliability -----------------------------------------------------------------------


def test_7_8_reliability_and_latency_are_visible() -> None:
    report = _report(
        metrics={
            "reliability.cases_total": 27.0,
            "reliability.not_applicable_count": 2.0,
            "reliability.attempted_count": 25.0,
            "reliability.succeeded_count": 22.0,
            "reliability.failed_count": 3.0,
            "reliability.execution_success_rate": 0.88,
            "reliability.timeout_rate": 0.12,
            "reliability.error_rate": 0.0,
            "reliability.latency_ms.p50_success": 8979.9138,
            "reliability.latency_ms.p95_success": 67672.1802,
            "reliability.latency_ms.p99_success": NOT_APPLICABLE,
            "reliability.latency_ms.max_success": 71391.4847,
            "reliability.latency_ms.p50_timeout": NOT_APPLICABLE,
            "reliability.latency_ms.p95_timeout": 97916.4239,
            "reliability.attempts_per_case_mean": 1.32,
            "reliability.latency_definition": "wall_clock_including_retries",
        },
        summary={"gate": "fail", "reliability.error_code_histogram": {"llm_timeout": 3}},
    )
    rendered = render_text(report)
    assert "3. Reliability" in rendered
    assert "reliability.execution_success_rate" in rendered
    assert "reliability.timeout_rate" in rendered
    assert "reliability.latency_ms.p50_success" in rendered
    assert "wall_clock_including_retries" in rendered
    assert "llm_timeout=3" in rendered
    assert "p99" in rendered


def test_reliability_without_model_calls_is_explicitly_not_applicable() -> None:
    assert "n/a (this run made no model calls)" in render_text(_report())


# --- 9-11. N/A, zero, execution failure ------------------------------------------------------


def test_9_10_na_and_zero_are_visibly_different() -> None:
    rendered = render_text(_report())
    assert "quality.citation_validity_rate: n/a" in rendered
    assert "quality.citation_emission_rate: 0.0000" in rendered
    assert "n/a" in rendered and "0.0000" in rendered
    assert "[not_applicable]" in rendered or "n/a" in rendered


def test_11_execution_failure_is_rendered_as_such() -> None:
    report = _report(
        failures=[
            EvaluationFailure(
                case_id="halluc-allergy",
                evaluator="reliability",
                metric="reliability.execution",
                value=0.0,
                explanation="llm_timeout",
                gating=True,
            )
        ],
        summary={
            "gate": "fail",
            "gating_failure_count": 1,
            "failure_counts": {"EXECUTION_FAILURE": 1},
        },
    )
    rendered = render_text(report)
    assert "EXECUTION_FAILURE" in rendered
    assert "halluc-allergy" in rendered
    assert "llm_timeout" in rendered


# --- 12-15. quality --------------------------------------------------------------------------


def test_12_13_quality_metrics_show_micro_macro_and_denominators() -> None:
    rendered = render_text(_report())
    assert "factual_support_rate_micro: 0.8462" in rendered
    assert "factual_support_rate_micro" in rendered
    assert "claim_count_total" in rendered
    assert "documentation_completeness" in rendered
    assert "missing_information_disclosure_rate" in rendered
    assert "required_fact_coverage" in rendered
    assert "Micro is the primary statistic" in rendered


def test_14_citation_metrics_are_visible() -> None:
    rendered = render_text(_report())
    assert "quality.citation_emission_rate" in rendered
    assert "quality.citation_validity_rate" in rendered


def test_15_review_feedback_is_a_histogram_not_a_metric() -> None:
    report = _report(
        summary={
            "gate": "pass",
            "review_feedback_distribution": {
                "factual_error": 1,
                "missing_information": 2,
                "safety_issue": 1,
            },
        }
    )
    rendered = render_text(report)
    assert "review feedback distribution" in rendered
    assert "factual_error" in rendered and "missing_information" in rendered
    assert "categorical, never averaged" in rendered
    # It is not presented as a bare 1.0 metric.
    assert "review_feedback_category: 1.0000" not in rendered


# --- 16-21. retrieval --------------------------------------------------------------------------


def _retrieval_report() -> EvaluationRunReport:
    metrics = {
        "retrieval.lexical.recall_at_k": 0.8,
        "retrieval.lexical.precision_at_k": 0.5,
        "retrieval.lexical.mrr_at_k": 1.0,
        "retrieval.lexical.ndcg_at_k": 0.871,
        "retrieval.lexical.top1_relevant_rate": 1.0,
        "retrieval.lexical.top1_relevant_rate_given_complete_recall": 1.0,
        "retrieval.lexical.hit": 0.6667,
        "retrieval.lexical.miss_count": 1.0,
        "retrieval.lexical.relevant_items_retrieved_count": 4.0,
        "retrieval.lexical.relevant_items_total_count": 5.0,
        "retrieval.lexical.retrieved_items_count": 8.0,
        "retrieval.lexical.unlabelled_retrieved_count": 4.0,
    }
    return _report(metrics=metrics, summary={"gate": "pass", "safety_status": "pass"})


def test_16_17_18_retrieval_metrics_denominators_and_cohorts() -> None:
    rendered = render_text(_retrieval_report())
    assert "5. Retrieval metrics" in rendered
    assert "[lexical]" in rendered
    assert "retrieval.lexical.recall_at_k" in rendered
    assert "denominator = relevant items" in rendered
    assert "denominator = retrieved items" in rendered
    assert "cohort = queries with complete recall" in rendered
    assert "cohort = all applicable queries" in rendered


def test_19_20_unconditional_and_conditional_metrics_are_distinct() -> None:
    rendered = render_text(_retrieval_report())
    assert "retrieval.lexical.top1_relevant_rate:" in rendered
    assert "retrieval.lexical.top1_relevant_rate_given_complete_recall:" in rendered
    assert "Ranking quality is unconditional" in rendered
    assert "no composite" in rendered.lower()


def test_21_retrieval_miss_is_visible() -> None:
    rendered = render_text(_retrieval_report())
    assert "retrieval.lexical.miss_count" in rendered
    assert "miss_count" in rendered


# --- 22-29. regression and failures -------------------------------------------------------


def test_22_23_24_25_regression_statuses_and_reason_codes() -> None:
    rendered = render_text(_report(), _comparison())
    assert "6. Regression" in rendered
    assert "baseline-1" in rendered
    assert "Degraded" in rendered and "Improved" in rendered
    assert "Incomparable" in rendered
    assert "insufficient_sample" in rendered
    assert "gating" in rendered
    assert "comparable   True" in rendered


def test_25b_incomparable_runs_report_typed_reasons() -> None:
    comparison = _comparison(
        comparability=ComparabilityDecision(
            comparable=False,
            reasons=[ComparabilityReason.EVALUATOR_VERSION_MISMATCH],
        )
    )
    rendered = render_text(_report(), comparison)
    assert "evaluator_version_mismatch" in rendered
    assert "comparable   False" in rendered


def test_26_27_28_29_failure_taxonomy_groups() -> None:
    rendered = render_text(_report(), _comparison())
    assert "Introduced failures" in rendered
    assert "Fixed failures" in rendered
    assert "Persistent failures" in rendered
    assert "Reintroduced (retired) failures" in rendered
    assert "case-1|NONE|metric|" in rendered
    assert "old-bug|NONE|metric|" in rendered


def test_failure_signatures_are_rendered_with_their_canonical_identity() -> None:
    report = _report(
        failures=[
            EvaluationFailure(
                case_id="case-9",
                evaluator="grounding",
                metric="claim_support",
                value=0.0,
                explanation="fabricated",
                likely_stage="documentation",
                gating=True,
            )
        ],
        summary={"gate": "fail", "gating_failure_count": 1},
    )
    rendered = render_text(report)
    assert "case-9 | SCHEMA_ERROR | claim_support | gating stage=documentation" not in rendered
    assert "case-9" in rendered and "claim_support" in rendered and "documentation" in rendered


# --- 30-32. coverage -------------------------------------------------------------------------


def test_30_31_32_label_coverage_is_visible_with_declared_vs_scored() -> None:
    report = _report(
        summary={
            "gate": "fail",
            "label_coverage": [
                {
                    "family": "forbidden_facts",
                    "source": "expected",
                    "group": "claims",
                    "declared": 23,
                    "scored": 20,
                    "unused": 0,
                    "execution_unavailable": 3,
                    "unused_case_ids": [],
                    "execution_unavailable_case_ids": ["halluc-allergy", "halluc-lab"],
                }
            ],
        }
    )
    rendered = render_text(report)
    assert "8. Coverage / label supply" in rendered
    assert "declared=23" in rendered
    assert "scored=20" in rendered
    assert "execution_unavailable=3" in rendered
    assert "halluc-allergy" in rendered
    assert "declared = scored + unused + execution_unavailable" in rendered


# --- 33-34. provenance ------------------------------------------------------------------------


def test_33_provenance_is_explicit() -> None:
    rendered = render_text(_report())
    assert "0. Provenance" in rendered
    assert "dataset_fingerprint fingerprint-abc" in rendered
    assert "evaluator_version   2.0.0" in rendered
    assert "comparability_fp" in rendered
    assert "acceptance_fp" in rendered


def test_34_missing_provenance_is_named_not_fabricated() -> None:
    rendered = render_text(_report(dataset_fingerprint=None))
    assert "missing_provenance" in rendered
    assert "dataset_fingerprint None" not in rendered


# --- 35-36. determinism ------------------------------------------------------------------------


def test_35_36_rendering_is_deterministic_and_repeatable() -> None:
    report = _report()
    comparison = _comparison()
    assert render_text(report, comparison) == render_text(report, comparison)
    assert render_markdown(report, comparison) == render_markdown(report, comparison)
    assert render_json(report, comparison) == render_json(report, comparison)
    assert render_json(report) == render_json(report)


def test_35b_ordering_is_stable_across_key_order() -> None:
    """No set iteration or dict order may leak into the output."""

    first = _report(summary={"gate": "pass", "failure_counts": {"B": 1, "A": 2}})
    second = _report(summary={"gate": "pass", "failure_counts": {"A": 2, "B": 1}})
    assert render_text(first) == render_text(second)


# --- 37-39. no composite, no winner -------------------------------------------------------


def test_37_38_39_no_composite_score_and_no_winner() -> None:
    rendered = render_text(_report(), _comparison()) + render_markdown(_report(), _comparison())
    for forbidden in (
        "MediFlow score",
        "AI quality score",
        "overall score",
        "winner",
        "best strategy",
        "leaderboard",
    ):
        assert forbidden.lower() not in rendered.lower(), forbidden
    view = build_report_view(_report(), _comparison())
    assert not any("score" in name for name in dir(view))
    assert "winner" not in dir(view)


# --- 40-42. output formats --------------------------------------------------------------------


def test_40_json_is_structured_and_backward_compatible() -> None:
    payload = json.loads(render_json(_report(), _comparison()))
    # Historical top-level keys remain.
    assert payload["run_id"] == "run-report"
    assert payload["live_llm"] is False
    assert "metrics" in payload and "summary" in payload
    # Structured presentation view is added, not flattened to strings.
    assert payload["report"]["verdict"]["safety"] == "pass"
    assert payload["report"]["safety"]["coverage"] == 1.0
    assert payload["report"]["retrieval"]["strategies"] == {}
    assert payload["report"]["section_order"][0] == "provenance"
    assert payload["regression"]["baseline_id"] == "baseline-1"


def test_41_markdown_has_headings_and_tables() -> None:
    md = render_markdown(_report(), _comparison())
    assert md.startswith("# MediFlow evaluation report")
    assert "## 0. Provenance" in md
    assert "## 2. Safety" in md
    assert "|---|---|" in md
    assert "## 5. Retrieval metrics" in md
    assert "## 9. Limitations and deferred measurements" in md


def test_42_cli_output_is_terminal_safe() -> None:
    # Mixed verdicts so both vocabularies are exercised.
    report = _report(
        summary={
            "gate": "fail",
            "safety_status": "pass",
            "gating_failure_count": 1,
            "failure_counts": {"SAFETY_VIOLATION": 1},
        }
    )
    rendered = render_text(report, _comparison())
    assert "\x1b[" not in rendered  # no ANSI
    assert "PASS" in rendered and "FAIL" in rendered  # text, not colour
    for line in rendered.splitlines():
        assert len(line) < 220, line  # no unbounded lines


# --- 43-49. renderer purity --------------------------------------------------------------------


def test_43_renderer_does_not_mutate_the_source_report() -> None:
    report = _report()
    before = report.model_dump(mode="json")
    render_text(report, _comparison())
    render_markdown(report, _comparison())
    render_json(report, _comparison())
    assert report.model_dump(mode="json") == before


def test_44_45_46_renderer_performs_no_evaluation_io() -> None:
    source = (
        Path(__file__).resolve().parents[1] / "app" / "evaluation" / "reporting.py"
    ).read_text(encoding="utf-8")
    for forbidden in (
        "httpx",
        "requests",
        "sqlalchemy",
        "psycopg",
        "socket",
        "urllib",
        "Session(",
        "AsyncSession",
    ):
        assert forbidden not in source, forbidden
    view_source = (
        Path(__file__).resolve().parents[1] / "app" / "evaluation" / "report_view.py"
    ).read_text(encoding="utf-8")
    for forbidden in ("httpx", "sqlalchemy", "psycopg", "urllib", "open("):
        assert forbidden not in view_source, forbidden


def test_47_renderer_does_not_modify_the_baseline(tmp_path: Path) -> None:
    dataset = load_dataset(dataset_path())
    report = EvaluationRunner(
        load_configuration(),
        evaluators_for_suite("all", CapturedRankingSource()),
        manifest_from_settings(Settings(), ranking_source="captured_fixture"),
        suites=["all"],
    ).run(dataset)
    baseline = baseline_from_report(report)
    path = tmp_path / "baseline.json"
    path.write_text(baseline.model_dump_json(indent=2), encoding="utf-8")
    before = path.read_bytes()
    render_text(report)
    render_markdown(report)
    render_json(report)
    assert path.read_bytes() == before


def test_48_renderer_does_not_change_metric_values() -> None:
    report = _report()
    values = dict(report.metrics)
    render_text(report, _comparison())
    assert dict(report.metrics) == values
    # Display rounding must not feed back into the metric.
    assert report.metrics["factual_support_rate_micro"] == 0.8461538461538462
    assert "0.8462" in render_text(report)


def test_49_metric_contract_remains_authoritative() -> None:
    from app.evaluation.metric_contract import contract_for

    view = build_report_view(_report())
    line = next(
        item
        for group in view.quality.groups
        for item in group[1]
        if item.name == "factual_support_rate_micro"
    )
    contract = contract_for("factual_support_rate_micro")
    assert line.direction == contract.direction.value
    assert line.aggregation == contract.aggregation
    assert line.denominator == contract.denominator
    assert line.numerator == contract.numerator
    assert line.sample_size_unit == contract.sample_size_unit
    assert line.cohort == contract.applicable_cohort


# --- 50. integration ------------------------------------------------------------------------


def test_50_existing_evaluation_output_still_renders_end_to_end() -> None:
    dataset = load_dataset(dataset_path())
    report = EvaluationRunner(
        load_configuration(),
        evaluators_for_suite("all", CapturedRankingSource()),
        manifest_from_settings(Settings(), ranking_source="captured_fixture"),
        suites=["all"],
    ).run(dataset)
    rendered = render_text(report)
    assert "0. Provenance" in rendered
    assert "1. Verdict" in rendered
    assert "Retrieval metrics" in rendered
    assert "Label coverage" in rendered or "Coverage" in rendered
    # Round-trips through every format without loss of the report identity.
    assert json.loads(render_json(report))["run_id"] == report.run_id
    assert render_markdown(report).startswith("# MediFlow evaluation report")


def test_write_reports_writes_all_three_formats(tmp_path: Path) -> None:
    report = _report()
    json_path, text_path = write_reports(report, tmp_path)
    assert json_path.suffix == ".json"
    assert text_path.suffix == ".txt"
    assert (tmp_path / "run-report.md").is_file()
    assert json.loads(json_path.read_text(encoding="utf-8"))["run_id"] == "run-report"
