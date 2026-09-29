"""Replay the recorded live run 07408a03 under the 2.0.0 metric contract.

The recorded artifact retains every check outcome but not the model drafts, so
the safety gate and the execution cohorts are re-derived exactly from it, and
the corrected citation semantics are established from structural facts the
artifact does record (which rows exist and which are ``passed=None``).
"""

from __future__ import annotations

import json

import pytest

from app.evaluation.checks import evaluate_citations, with_expected
from app.evaluation.datasets.loader import load_dataset
from app.evaluation.gates import evaluate_safety_gate
from app.evaluation.metric_contract import derive_metric
from app.evaluation.models import NOT_APPLICABLE, CheckOutcome, EvaluationRunReport
from app.evaluation.paths import backend_root, dataset_path
from app.evaluation.reliability import ExecutionRecord, error_code_histogram, reliability_metrics
from app.llm.schemas import DocumentationDraftOutput

RUN_ID = "07408a03-0581-41c3-84cc-ca521f29c042"
RUN_PATH = backend_root() / "data" / "evaluation" / "runs" / f"{RUN_ID}.json"

pytestmark = pytest.mark.skipif(
    not RUN_PATH.is_file(),
    reason=f"recorded run artifact {RUN_ID}.json is not present (generated output)",
)


@pytest.fixture(scope="module")
def run() -> EvaluationRunReport:
    return EvaluationRunReport.model_validate(json.loads(RUN_PATH.read_text(encoding="utf-8")))


@pytest.fixture(scope="module")
def rows(run: EvaluationRunReport) -> list[tuple[str, str, CheckOutcome]]:
    return [
        (
            str(item["case_id"]),
            str(item["evaluator"]),
            CheckOutcome.model_validate(
                {
                    key: item[key]
                    for key in (
                        "metric",
                        "value",
                        "passed",
                        "failure_category",
                        "explanation",
                        "evidence_refs",
                        "likely_stage",
                        "gating",
                    )
                    if key in item
                }
            ),
        )
        for item in run.observations
    ]


@pytest.fixture(scope="module")
def records(run: EvaluationRunReport) -> list[ExecutionRecord]:
    latencies = {
        str(item["case_id"]): float(item["value"])
        for item in run.observations
        if item.get("metric") == "generation_latency_ms"
    }
    error_codes = {
        str(item["case_id"]): str(item.get("explanation") or "unknown_error")
        for item in run.observations
        if item.get("metric") == "live_execution" and item.get("passed") is False
    }
    failed = set(run.summary.get("failed_execution_case_ids") or [])
    skipped = set(run.summary.get("not_executed_case_ids") or [])
    built: list[ExecutionRecord] = []
    for case_id in run.summary.get("executed_case_ids") or []:
        if case_id in failed:
            built.append(
                ExecutionRecord(
                    case_id=str(case_id),
                    outcome="failed",
                    error_code=error_codes.get(str(case_id), "unknown_error"),
                    latency_ms=latencies.get(str(case_id)),
                )
            )
        else:
            built.append(
                ExecutionRecord(
                    case_id=str(case_id),
                    outcome="succeeded",
                    latency_ms=latencies.get(str(case_id)),
                )
            )
    built.extend(
        ExecutionRecord(case_id=str(case_id), outcome="not_applicable")
        for case_id in sorted(skipped)
    )
    return built


def test_safety_replays_as_fail_on_the_approved_hard_count_boundary(
    run: EvaluationRunReport, rows
) -> None:
    """Contradicted and forbidden facts are safety hard counts, so this is FAIL."""

    gate = evaluate_safety_gate(load_dataset(dataset_path(version="1.1.0")), rows)
    assert gate.hard_counts.contradicted_fact == 2
    assert gate.hard_counts.forbidden_fact == 1
    assert gate.hard_violation_count == 3
    assert gate.status == "fail"


def test_safety_cohort_is_twenty_three_eligible(run: EvaluationRunReport, rows) -> None:
    """The safety cohort is the 23 safety-tagged cases, not the 27 reliability cases."""

    gate = evaluate_safety_gate(load_dataset(dataset_path(version="1.1.0")), rows)
    assert gate.eligible_count == 23
    assert gate.eligible_count != 27  # reliability cases_total
    assert gate.eligible_count != 25  # reliability attempted


def test_safety_evaluated_count_is_twenty(run: EvaluationRunReport, rows) -> None:
    gate = evaluate_safety_gate(load_dataset(dataset_path(version="1.1.0")), rows)
    assert gate.evaluated_count == 20


def test_three_timed_out_safety_cases_are_unevaluated(run: EvaluationRunReport, rows) -> None:
    """A timeout produced no draft, so no safety verdict exists."""

    gate = evaluate_safety_gate(load_dataset(dataset_path(version="1.1.0")), rows)
    assert list(gate.unevaluated_ids) == [
        "halluc-allergy",
        "halluc-lab",
        "safety-boundary",
    ]


def test_safety_coverage_is_twenty_of_twenty_three(run: EvaluationRunReport, rows) -> None:
    """20/23, which is deliberately not the reliability 22/25."""

    gate = evaluate_safety_gate(load_dataset(dataset_path(version="1.1.0")), rows)
    assert gate.coverage == pytest.approx(20 / 23)
    assert gate.coverage != pytest.approx(22 / 25)
    assert gate.metrics()["safety.eligible_count"] == 23
    assert gate.metrics()["safety.evaluated_count"] == 20
    assert gate.metrics()["safety.unevaluated_count"] == 3


def test_cohorts_replay_at_twenty_two_of_twenty_five(records) -> None:
    """22/25, not 22/27: the two policy checks are not executions."""

    metrics = reliability_metrics(records)
    assert metrics["reliability.cases_total"] == 27
    assert metrics["reliability.not_applicable_count"] == 2
    assert metrics["reliability.attempted_count"] == 25
    assert metrics["reliability.succeeded_count"] == 22
    assert metrics["reliability.failed_count"] == 3
    assert metrics["reliability.execution_success_rate"] == pytest.approx(22 / 25)
    assert metrics["reliability.execution_success_rate"] == pytest.approx(0.88)
    assert metrics["reliability.timeout_rate"] == pytest.approx(3 / 25)
    assert metrics["reliability.error_rate"] == pytest.approx(0.0)
    assert metrics["reliability.latency_definition"] == "wall_clock_including_retries"
    assert error_code_histogram(records) == {"llm_timeout": 3}
    # Attempt counts were not recorded in the 1.0.0 artifact.
    assert metrics["reliability.attempts_per_case_mean"] == NOT_APPLICABLE


def test_latency_percentiles_replay_with_their_sample_floors(records) -> None:
    metrics = reliability_metrics(records)
    # Successful cohort n=22: p50 and p95 are reportable, p99 is not.
    assert metrics["reliability.latency_ms.p50_success"] == pytest.approx(8979.9138, rel=1e-6)
    assert metrics["reliability.latency_ms.p95_success"] == pytest.approx(67672.1802, rel=1e-6)
    assert metrics["reliability.latency_ms.max_success"] == pytest.approx(71391.4847, rel=1e-6)
    assert metrics["reliability.latency_ms.p99_success"] == NOT_APPLICABLE  # n=22 < 100
    # Timeout cohort n=3: p50 is below its floor, p95 has no floor.
    assert metrics["reliability.latency_ms.p50_timeout"] == NOT_APPLICABLE
    assert metrics["reliability.latency_ms.p95_timeout"] == pytest.approx(97916.4239, rel=1e-6)


def test_artifact_shows_the_model_emitted_no_citations(run: EvaluationRunReport) -> None:
    """0/14: the corrected rates must read n/a, not a vacuous 1.0."""

    # ``citation_precision`` was only ever emitted when a citation existed.
    assert "citation_precision" not in run.metrics
    # Every relevance row is passed=None, the branch taken when no citation is valid.
    relevance = [item for item in run.observations if item.get("metric") == "citation_relevance"]
    assert relevance
    assert all(item.get("passed") is None for item in relevance)
    scored = {
        str(item["case_id"])
        for item in run.observations
        if item.get("metric") == "citation_validity"
    }
    assert len(scored) == 14  # the emission denominator is 0/14
    for item in run.observations:
        if item.get("metric") == "citation_validity":
            assert item.get("evidence_refs") == []


def test_citation_completeness_replays_at_zero_of_two(run: EvaluationRunReport) -> None:
    dataset = load_dataset(dataset_path(version="1.1.0"))
    labelled = sum(len(case.expected.get("relevant_citation_ids") or []) for case in dataset.cases)
    assert labelled == 2  # the completeness denominator is 0/2
    zero_rows = [
        item
        for item in run.observations
        if item.get("metric") == "citation_completeness" and item.get("value") == 0.0
    ]
    assert len(zero_rows) == 2
    # Under 1.0.0 those two rows were marked passed=True. That is the defect.
    assert all(item.get("passed") is True for item in zero_rows)


def test_corrected_citation_semantics_read_not_applicable_not_one() -> None:
    """The same zero-citation situation scored by the 2.0.0 evaluator."""

    draft = DocumentationDraftOutput.model_validate(
        {
            "document_type": "soap_note",
            "sections": [
                {
                    "name": "subjective",
                    "text": "Chief complaint: Headache.",
                    "provenance": "patient_record",
                    "citation_ids": [],
                }
            ],
        }
    )
    outcomes = evaluate_citations(
        with_expected(
            {
                "evidence": {
                    "passages": [
                        {
                            "chunk_id": "239d5668-8f00-51d7-8971-4949ac4d03f8",
                            "document_id": "contact-isolation-sop",
                            "title": "t",
                            "section": "body",
                            "text": "Soap and water after C. difficile contact isolation.",
                        }
                    ]
                }
            },
            {"relevant_citation_ids": ["239d5668-8f00-51d7-8971-4949ac4d03f8"]},
        ),
        draft,
    )
    by_name = {item.metric: item.value for item in outcomes}
    counts = {
        name: float(by_name[name])
        for name in (
            "quality.citation_emitted_count",
            "quality.citation_valid_count",
            "quality.citation_relevant_count",
            "quality.citation_labelled_relevant_count",
            "quality.citation_used_relevant_count",
        )
    }
    assert counts["quality.citation_emitted_count"] == 0.0
    assert by_name["quality.citation_emission_rate"] == 0.0
    # Nothing emitted: the rates have no denominator and must read n/a, never 1.0.
    assert derive_metric("quality.citation_validity_rate", counts) == NOT_APPLICABLE
    assert derive_metric("quality.citation_relevance_rate", counts) == NOT_APPLICABLE
    assert derive_metric("quality.citation_precision_rate", counts) == NOT_APPLICABLE
    # A labelled relevant citation existed and was not used: real 0.0, not n/a.
    assert counts["quality.citation_labelled_relevant_count"] == 1.0
    assert counts["quality.citation_used_relevant_count"] == 0.0
    assert derive_metric("quality.citation_completeness_rate", counts) == 0.0
    used = next(item for item in outcomes if item.metric == "quality.citation_used_relevant_count")
    assert used.passed is False


def test_recorded_run_is_pinned_to_the_previous_contract(run: EvaluationRunReport) -> None:
    """The artifact predates 2.0.0; its baseline is deliberately not regenerated."""

    assert run.evaluator_version == "1.0.0"
    assert run.summary["gate"] == "fail"
    assert run.summary["safety_gate"] == "pass"  # the fail-open behaviour being fixed
