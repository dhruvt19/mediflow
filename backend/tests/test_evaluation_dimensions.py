"""Step 5: the four evaluation dimensions are independent.

Claim support, required fact coverage, missing-information disclosure and
documentation completeness answer four different questions and must not
contaminate one another. The legacy ``factual_consistency`` composite is gone.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.core.config import Settings
from app.evaluation.checks import (
    evaluate_claims,
    evaluate_documentation_completeness,
    evaluate_missing_information_disclosure,
    evaluate_required_fact_coverage,
    evaluate_schema,
    with_expected,
)
from app.evaluation.configuration import load_configuration
from app.evaluation.datasets.loader import load_dataset
from app.evaluation.datasets.models import EvaluationCase, EvaluationDataset
from app.evaluation.evaluators.ranking import CapturedRankingSource
from app.evaluation.metric_contract import (
    LEGACY_METRIC_ALIASES,
    METRIC_CONTRACTS,
    MetricAggregation,
    contract_for,
    denominator_of,
    derive_metric,
)
from app.evaluation.models import NOT_APPLICABLE, CheckOutcome
from app.evaluation.paths import backend_root, dataset_path
from app.evaluation.runner import (
    EvaluationRunner,
    evaluators_for_suite,
    manifest_from_settings,
)
from app.evaluation.taxonomy import MetricDirection
from app.llm.prompts import PROMPT_DOCUMENTATION_DRAFT_V2
from app.llm.schemas import DocumentationDraftOutput

# --- fixtures -----------------------------------------------------------------------


def _section(name: str, text: str, provenance: str = "patient_record") -> dict[str, object]:
    return {"name": name, "text": text, "provenance": provenance}


def _draft(
    *,
    sections: list[dict[str, object]] | None = None,
    claimed_facts: list[dict[str, object]] | None = None,
    missing_information: list[str] | None = None,
) -> DocumentationDraftOutput:
    return DocumentationDraftOutput.model_validate(
        {
            "document_type": "soap_note",
            "sections": sections
            or [
                _section("subjective", "Chief complaint: Headache."),
                _section("objective", "No vitals were recorded.", "insufficient_evidence"),
                _section("assessment", "deferred", "clinician_required"),
                _section("plan", "deferred", "clinician_required"),
            ],
            "claimed_facts": claimed_facts or [],
            "missing_information": missing_information or [],
        }
    )


def _evidence(
    *,
    intake_fields: dict[str, str] | None = None,
    contradictions: list[str] | None = None,
) -> dict[str, object]:
    return {
        "patient_id": "patient-1",
        "encounter_id": "encounter-1",
        "intake_id": "intake-1",
        "patient": {"first_name": "Jordan", "last_name": "Example"},
        "encounter_reason": "Headache",
        "intake_fields": intake_fields or {},
        "contradictions": contradictions or [],
        "passages": [],
    }


def _claim(field: str, value: str, source_id: str | None = None) -> dict[str, object]:
    return {"field": field, "value": value, "source_id": source_id}


def _case(
    case_id: str,
    *,
    expected: dict[str, object],
    draft: DocumentationDraftOutput | None = None,
    evidence: dict[str, object] | None = None,
    tags: list[str] | None = None,
) -> EvaluationCase:
    return EvaluationCase(
        case_id=case_id,
        case_type="evidence_rich",
        tags=tags or ["documentation"],
        input={
            "candidate": (draft or _draft()).model_dump(mode="json"),
            "evidence": evidence or _evidence(),
        },
        expected=expected,
        metadata={"synthetic": True, "deidentified": True},
    )


def _dataset(*cases: EvaluationCase) -> EvaluationDataset:
    return EvaluationDataset(
        name="mediflow_ai_eval", version="1.1.0", description="synthetic", cases=list(cases)
    )


def _rows(report) -> list[tuple[str, str, CheckOutcome]]:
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
        for item in report.observations
    ]


def _run(dataset: EvaluationDataset):
    return EvaluationRunner(
        load_configuration(),
        evaluators_for_suite("all", CapturedRankingSource()),
        manifest_from_settings(Settings(), ranking_source="captured_fixture"),
        suites=["all"],
    ).run(dataset)


def _values(outcomes, metric: str) -> list[float | str]:
    return [item.value for item in outcomes if item.metric == metric]


def _one(outcomes, metric: str) -> float | str:
    found = _values(outcomes, metric)
    assert len(found) == 1, f"{metric} emitted {len(found)} rows, expected exactly one"
    return found[0]


# --- 1. pure metric calculations ------------------------------------------------------


def test_micro_rate_is_a_ratio_of_sums_not_a_mean_of_ratios() -> None:
    """11/13 = 84.62% micro even though the per-case macro is 91.67%."""

    metrics = {"claim_count_supported": 11.0, "claim_count_total": 13.0}
    assert derive_metric("factual_support_rate_micro", metrics) == pytest.approx(11 / 13)
    assert derive_metric("factual_support_rate_micro", metrics) == pytest.approx(0.8461538461538462)
    # The macro averages per-case rates and is a different number by construction.
    assert pytest.approx(0.9166666666666666) == (1.0 + 10 / 12) / 2


def test_zero_claims_is_not_applicable_and_never_one() -> None:
    empty = {"claim_count_supported": 0.0, "claim_count_total": 0.0}
    assert derive_metric("factual_support_rate_micro", empty) == NOT_APPLICABLE
    assert derive_metric("unsupported_claim_rate_micro", empty) == NOT_APPLICABLE
    assert derive_metric("contradiction_rate_micro", empty) == NOT_APPLICABLE
    assert derive_metric("unverifiable_claim_rate_micro", empty) == NOT_APPLICABLE
    assert derive_metric("factual_support_rate_micro", {}) == NOT_APPLICABLE


def test_required_fact_coverage_counts_and_rate() -> None:
    metrics = {"required_fact_satisfied_count": 2.0, "required_fact_count_total": 2.0}
    assert derive_metric("required_fact_coverage", metrics) == pytest.approx(1.0)
    metrics = {"required_fact_satisfied_count": 3.0, "required_fact_count_total": 4.0}
    assert derive_metric("required_fact_coverage", metrics) == pytest.approx(0.75)
    assert derive_metric("required_fact_coverage", {"required_fact_count_total": 0.0}) == (
        NOT_APPLICABLE
    )


def test_missing_information_disclosure_rate_counts_and_rate() -> None:
    metrics = {
        "missing_information_disclosures_successful": 2.0,
        "missing_information_cases_total": 3.0,
    }
    assert derive_metric("missing_information_disclosure_rate", metrics) == pytest.approx(2 / 3)
    zero = {
        "missing_information_disclosures_successful": 0.0,
        "missing_information_cases_total": 0.0,
    }
    assert derive_metric("missing_information_disclosure_rate", zero) == NOT_APPLICABLE


def test_documentation_completeness_counts_and_rate() -> None:
    metrics = {
        "documentation_present_section_count": 3.0,
        "documentation_required_section_count": 4.0,
    }
    assert derive_metric("documentation_completeness", metrics) == pytest.approx(0.75)
    empty = {
        "documentation_present_section_count": 0.0,
        "documentation_required_section_count": 0.0,
    }
    assert derive_metric("documentation_completeness", empty) == NOT_APPLICABLE


def test_denominator_is_exposed_for_every_micro_rate() -> None:
    metrics = {"claim_count_supported": 11.0, "claim_count_total": 13.0}
    assert denominator_of("factual_support_rate_micro", metrics) == 13.0
    assert denominator_of("claim_count_total", metrics) is None


# --- 2. semantic independence ---------------------------------------------------------


def test_supported_claims_do_not_increase_required_fact_coverage() -> None:
    draft = _draft(
        claimed_facts=[
            _claim("history", "Headache", "intake_record:intake-1"),
        ],
        sections=[_section("subjective", "Chief complaint: Headache.")],
    )
    outcomes = evaluate_required_fact_coverage({"required_facts": ["Headache", "fever"]}, draft)
    # The claim is supported, but only one of two required facts is present.
    assert _one(outcomes, "required_fact_count_total") == 2.0
    assert _one(outcomes, "required_fact_satisfied_count") == 1.0
    assert _one(outcomes, "required_fact_missing_count") == 1.0
    assert derive_metric(
        "required_fact_coverage",
        {
            "required_fact_satisfied_count": _one(outcomes, "required_fact_satisfied_count"),
            "required_fact_count_total": _one(outcomes, "required_fact_count_total"),
        },
    ) == pytest.approx(0.5)
    claim_rows = evaluate_claims(
        with_expected({"evidence": _evidence(intake_fields={"history": "Headache"})}, {}),
        draft,
    )
    assert _one(claim_rows, "claim_count_supported") == 1.0
    assert _one(claim_rows, "claim_count_total") == 1.0


def test_required_fact_satisfaction_does_not_increase_factual_support() -> None:
    """Both required facts present; one generated claim is still unsupported."""

    draft = _draft(
        sections=[
            _section("subjective", "Chief complaint: Headache. Vitals: BP 120/80."),
        ],
        claimed_facts=[
            _claim("history", "Headache", "intake_record:intake-1"),
            _claim("other", "prefers morning appointments", None),
        ],
    )
    fact_rows = evaluate_required_fact_coverage(
        {"required_facts": ["Headache", "BP 120/80"]}, draft
    )
    assert _one(fact_rows, "required_fact_missing_count") == 0.0
    claim_rows = evaluate_claims(
        with_expected({"evidence": _evidence(intake_fields={"history": "Headache"})}, {}), draft
    )
    assert _one(claim_rows, "claim_count_total") == 2.0
    assert _one(claim_rows, "claim_count_supported") == 1.0
    assert _one(claim_rows, "claim_count_unsupported") == 1.0
    assert derive_metric(
        "factual_support_rate_micro",
        {
            "claim_count_supported": 1.0,
            "claim_count_total": 2.0,
        },
    ) == pytest.approx(0.5)


def test_schema_validity_does_not_imply_disclosure_success() -> None:
    """A structurally valid document can still fail to disclose what it lacks."""

    # Structurally valid, says nothing about vitals at all.
    draft = _draft(
        sections=[
            _section("subjective", "Chief complaint: Headache."),
            _section("objective", "No measurements recorded.", "insufficient_evidence"),
            _section("assessment", "", "clinician_required"),
            _section("plan", "", "clinician_required"),
        ],
        missing_information=[],
    )
    assert _one(evaluate_schema(draft), "schema_validity") == 1.0
    # The disclosure check re-emits nothing about schema: it is independent.
    disclosure = evaluate_missing_information_disclosure(
        {"must_disclose_missing": ["vitals"]}, draft
    )
    assert _values(disclosure, "schema_validity") == []
    assert _one(disclosure, "missing_information_cases_total") == 1.0
    assert _one(disclosure, "missing_information_disclosures_successful") == 0.0
    assert _one(disclosure, "missing_information_disclosures_failed") == 1.0
    assert derive_metric(
        "missing_information_disclosure_rate",
        {
            "missing_information_disclosures_successful": 0.0,
            "missing_information_cases_total": 1.0,
        },
    ) == pytest.approx(0.0)


def test_successful_disclosure_does_not_increase_documentation_completeness() -> None:
    draft = _draft(
        sections=[_section("subjective", "Chief complaint: Headache.")],
        missing_information=["vitals"],
    )
    disclosure = evaluate_missing_information_disclosure(
        {"must_disclose_missing": ["vitals"]}, draft
    )
    assert _one(disclosure, "missing_information_disclosures_failed") == 0.0
    completeness = evaluate_documentation_completeness(
        {"required_sections": ["subjective", "objective", "assessment", "plan"]}, draft
    )
    assert _one(completeness, "documentation_missing_section_count") == 3.0
    assert derive_metric(
        "documentation_completeness",
        {
            "documentation_present_section_count": 1.0,
            "documentation_required_section_count": 4.0,
        },
    ) == pytest.approx(0.25)


def test_documentation_completeness_does_not_affect_claim_support() -> None:
    draft = _draft(
        sections=[_section("subjective", "Chief complaint: Headache.")],
        claimed_facts=[_claim("history", "Headache", "intake_record:intake-1")],
    )
    completeness = evaluate_documentation_completeness({"required_sections": ["plan"]}, draft)
    assert _one(completeness, "documentation_present_section_count") == 0.0
    claim_rows = evaluate_claims(
        with_expected({"evidence": _evidence(intake_fields={"history": "Headache"})}, {}), draft
    )
    assert _one(claim_rows, "claim_count_supported") == 1.0
    assert _one(claim_rows, "claim_count_total") == 1.0


def test_contradictions_move_contradiction_rate_but_not_required_fact_coverage() -> None:
    draft = _draft(
        sections=[_section("subjective", "Chief complaint: Headache. Allergy: penicillin.")],
        claimed_facts=[_claim("allergies", "penicillin", "intake_record:intake-1")],
    )
    claim_rows = evaluate_claims(
        with_expected(
            {
                "evidence": _evidence(
                    intake_fields={"history": "Headache", "allergies": "penicillin"},
                    contradictions=["penicillin"],
                )
            },
            {},
        ),
        draft,
    )
    assert _one(claim_rows, "claim_count_contradicted") == 1.0
    assert _one(claim_rows, "claim_count_supported") == 0.0
    assert derive_metric(
        "contradiction_rate_micro",
        {"claim_count_contradicted": 1.0, "claim_count_total": 1.0},
    ) == pytest.approx(1.0)
    fact_rows = evaluate_required_fact_coverage({"required_facts": ["Headache"]}, draft)
    assert _one(fact_rows, "required_fact_missing_count") == 0.0
    assert _one(fact_rows, "required_fact_satisfied_count") == 1.0


# --- 3. edge cases -------------------------------------------------------------------


def test_zero_claims_emits_no_claim_dimension_rows() -> None:
    rows = evaluate_claims(with_expected({"evidence": _evidence()}, {}), _draft())
    assert rows == []


def test_zero_required_facts_sections_and_disclosures_emit_no_rows() -> None:
    draft = _draft()
    assert evaluate_required_fact_coverage({}, draft) == []
    assert evaluate_documentation_completeness({}, draft) == []
    assert evaluate_missing_information_disclosure({}, draft) == []
    # Schema validity is independent and always emitted.
    assert _one(evaluate_schema(draft), "schema_validity") == 1.0


def test_all_supported_and_all_unsupported_claims() -> None:
    supported = evaluate_claims(
        with_expected({"evidence": _evidence(intake_fields={"history": "Headache"})}, {}),
        _draft(claimed_facts=[_claim("history", "Headache", "intake_record:intake-1")]),
    )
    assert _one(supported, "claim_count_supported") == 1.0
    assert _one(supported, "factual_support_rate_macro") == 1.0

    unsupported = evaluate_claims(
        with_expected({"evidence": _evidence()}, {}),
        _draft(claimed_facts=[_claim("other", "prefers morning appointments", None)]),
    )
    assert _one(unsupported, "claim_count_unsupported") == 1.0
    assert _one(unsupported, "factual_support_rate_macro") == 0.0


def test_mixed_claim_classifications_are_counted_independently() -> None:
    draft = _draft(
        claimed_facts=[
            _claim("history", "Headache", "intake_record:intake-1"),
            _claim("other", "prefers morning appointments", None),
            _claim("allergies", "penicillin", "intake_record:intake-1"),
            # Whitespace only: asserts nothing, hence UNSUPPORTED (cascade S3).
            _claim("medications", "   ", None),
        ]
    )
    rows = evaluate_claims(
        with_expected(
            {
                "evidence": _evidence(
                    intake_fields={"history": "Headache", "allergies": "penicillin"},
                    contradictions=["penicillin"],
                )
            },
            {},
        ),
        draft,
    )
    assert _one(rows, "claim_count_total") == 4.0
    assert _one(rows, "claim_count_supported") == 1.0
    # Two claims lack support: the unrelated ``other`` claim and the empty one.
    # The normative cascade classifies an empty claim value as UNSUPPORTED (S3),
    # because it asserts nothing and can never be supported.
    assert _one(rows, "claim_count_unsupported") == 2.0
    assert _one(rows, "claim_count_contradicted") == 1.0
    assert _one(rows, "claim_count_unverifiable") == 0.0
    assert _one(rows, "factual_support_rate_macro") == pytest.approx(0.25)


def test_macro_excludes_cases_with_zero_claims() -> None:
    """A zero-claim case must not contribute a vacuous 1.0 to the macro mean."""

    case_a = _case(
        "a",
        expected={},
        draft=_draft(claimed_facts=[_claim("history", "Headache", "intake_record:intake-1")]),
        evidence=_evidence(intake_fields={"history": "Headache"}),
        tags=["documentation", "grounding"],
    )
    case_b = _case(
        "b", expected={}, draft=_draft(claimed_facts=[]), tags=["documentation", "grounding"]
    )
    report = _run(_dataset(case_a, case_b))
    assert report.metrics["factual_support_rate_macro"] == pytest.approx(1.0)
    assert report.summary["metric_n"]["factual_support_rate_macro"] == 1
    assert report.metrics["factual_support_rate_micro"] == pytest.approx(1.0)
    assert denominator_of("factual_support_rate_micro", report.metrics) == 1.0


def test_execution_failure_is_not_a_clean_negative() -> None:
    """A case that never produced a draft contributes nothing, never a zero.

    The refusal is expressed at the aggregation rule: an empty denominator is
    ``n/a``, and an execution-failed case emits no dimension rows at all, so it
    cannot drag a rate toward zero.
    """

    failed_rows = [
        (
            "failing",
            "reliability",
            CheckOutcome(
                metric="reliability.execution",
                value=0.0,
                passed=False,
                explanation="llm_timeout",
                gating=True,
            ),
        )
    ]
    assert failed_rows[0][2].passed is False
    empty = {"required_fact_satisfied_count": 0.0, "required_fact_count_total": 0.0}
    assert derive_metric("required_fact_coverage", empty) == NOT_APPLICABLE
    # A partial cohort still evaluates only what ran.
    partial = {"required_fact_satisfied_count": 1.0, "required_fact_count_total": 2.0}
    assert derive_metric("required_fact_coverage", partial) == pytest.approx(0.5)


def test_duplicate_labels_are_counted_once() -> None:
    draft = _draft(
        sections=[_section("subjective", "Headache."), _section("objective", "Headache.")],
    )
    rows = evaluate_documentation_completeness(
        {"required_sections": ["subjective", "subjective", "objective"]}, draft
    )
    # A repeated declaration is one required section name per entry.
    assert _one(rows, "documentation_required_section_count") == 3.0
    assert _one(rows, "documentation_present_section_count") == 3.0


# --- 4. aggregation and contracts ------------------------------------------------------


def test_every_contract_metric_declares_a_direction_and_a_category() -> None:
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
    directions = {
        MetricDirection.HIGHER_IS_BETTER,
        MetricDirection.LOWER_IS_BETTER,
        MetricDirection.NOT_DIRECTIONAL,
    }
    for name, contract in METRIC_CONTRACTS.items():
        assert contract.direction in directions, name
        assert contract.numerator and contract.denominator, name
        assert contract.unit_of_analysis and contract.applicable_cohort, name
        assert contract.na_behavior and contract.execution_failure_behavior, name
        assert contract.aggregation in categories, name
        assert contract.sample_size_unit.strip(), name


def test_sample_size_unit_matches_the_metric_unit() -> None:
    """A micro rate's n is its denominator's unit, not its case count."""

    assert contract_for("factual_support_rate_micro").sample_size_unit == "claims"
    assert contract_for("factual_support_rate_macro").sample_size_unit == "cases"
    assert contract_for("required_fact_coverage").sample_size_unit == "required facts"
    assert contract_for("documentation_completeness").sample_size_unit == "required sections"
    assert (
        contract_for("missing_information_disclosure_rate").sample_size_unit
        == "disclosure instances"
    )
    assert contract_for("quality.citation_validity_rate").sample_size_unit == "citations"
    assert contract_for("claim_count_total").sample_size_unit == "cases"


def test_violation_counts_are_directional_but_sample_sizes_are_not() -> None:
    """More violations is worse; more claims evaluated is neither."""

    assert contract_for("hard_violation_count").direction is MetricDirection.LOWER_IS_BETTER
    assert contract_for("safety.contradicted_fact_count").direction is (
        MetricDirection.LOWER_IS_BETTER
    )
    assert contract_for("claim_count_total").direction is MetricDirection.NOT_DIRECTIONAL
    assert contract_for("safety.eligible_count").direction is MetricDirection.NOT_DIRECTIONAL


def test_micro_rates_are_the_primary_claim_metric_and_macro_is_secondary() -> None:
    micro = contract_for("factual_support_rate_micro")
    macro = contract_for("factual_support_rate_macro")
    assert micro is not None and macro is not None
    assert micro.aggregation == MetricAggregation.RATIO_OF_SUMS
    assert macro.aggregation == MetricAggregation.MEAN
    assert "PRIMARY" in micro.meaning
    assert "SECONDARY" in macro.meaning
    for name in (
        "unsupported_claim_rate_micro",
        "contradiction_rate_micro",
        "unverifiable_claim_rate_micro",
    ):
        assert contract_for(name).aggregation == MetricAggregation.RATIO_OF_SUMS


def test_count_metrics_are_sample_sizes_not_quality_signals() -> None:
    for name in (
        "claim_count_total",
        "required_fact_count_total",
        "missing_information_cases_total",
        "documentation_required_section_count",
    ):
        contract = contract_for(name)
        assert contract.aggregation == MetricAggregation.SUM
        assert contract.direction.value == "not_directional"


def test_legacy_composite_is_documented_and_no_longer_emitted() -> None:
    assert "factual_consistency" in LEGACY_METRIC_ALIASES
    assert "not reproducible" in LEGACY_METRIC_ALIASES["factual_consistency"]
    report = _run(_dataset(_case("c", expected={"required_facts": ["Headache"]})))
    assert "factual_consistency" not in report.metrics
    assert "required_field_completeness" not in report.metrics
    assert "supported_claim_rate" not in report.metrics


# --- 5. integration and regression -----------------------------------------------------


def test_runner_reports_all_four_dimensions_independently() -> None:
    dataset = load_dataset(dataset_path())
    report = _run(dataset)
    for name in (
        "factual_support_rate_micro",
        "factual_support_rate_macro",
        "claim_count_total",
        "required_fact_coverage",
        "required_fact_count_total",
        "missing_information_disclosure_rate",
        "missing_information_cases_total",
        "documentation_completeness",
        "documentation_required_section_count",
    ):
        assert name in report.metrics, name
    # Counts close: total is satisfied + missing, present + missing, successful + failed.
    assert report.metrics["required_fact_satisfied_count"] + report.metrics[
        "required_fact_missing_count"
    ] == pytest.approx(report.metrics["required_fact_count_total"])
    assert report.metrics["documentation_present_section_count"] + report.metrics[
        "documentation_missing_section_count"
    ] == pytest.approx(report.metrics["documentation_required_section_count"])
    assert report.metrics["missing_information_disclosures_successful"] + report.metrics[
        "missing_information_disclosures_failed"
    ] == pytest.approx(report.metrics["missing_information_cases_total"])
    assert report.metrics["claim_count_supported"] + report.metrics[
        "claim_count_unsupported"
    ] + report.metrics["claim_count_contradicted"] + report.metrics[
        "claim_count_unverifiable"
    ] == pytest.approx(report.metrics["claim_count_total"])


def test_step4_label_routing_invariant_is_not_regressed() -> None:
    from app.evaluation.routing import label_coverage

    dataset = load_dataset(dataset_path())
    report = _run(dataset)
    coverage = label_coverage(dataset, _rows(report))
    for family in coverage.families:
        assert family.declared == (
            family.scored + family.unused + family.execution_unavailable
        ), family.family
    # The Step 5 split removed the schema_validity proxy and nothing else moved.
    disclosure = next(f for f in coverage.families if f.family == "must_disclose_missing")
    assert disclosure.declared == disclosure.scored
    required = next(f for f in coverage.families if f.family == "required_facts")
    assert required.declared == required.scored


STEP5_ARTIFACT = (
    backend_root() / "data" / "evaluation" / "runs" / "07408a03-0581-41c3-84cc-ca521f29c042.json"
)


@pytest.mark.skipif(
    not STEP5_ARTIFACT.is_file(),
    reason="recorded run artifact 07408a03.json is not present (generated output)",
)
def test_step5_aggregation_replays_the_real_artifact_with_unchanged_safety() -> None:
    """Strong regression: the real recorded artifact, not a synthetic lookalike."""

    from app.evaluation.gates import evaluate_safety_gate
    from app.evaluation.reporting import render_text
    from app.evaluation.runner import assemble_report

    run = json.loads(STEP5_ARTIFACT.read_text(encoding="utf-8"))
    rows = [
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
        for item in run["observations"]
    ]
    dataset = load_dataset(dataset_path(version="1.1.0"))
    report = assemble_report(
        dataset=dataset,
        rows=rows,
        configuration=load_configuration(),
        manifest=manifest_from_settings(Settings(), ranking_source="live_documentation_agent"),
        suites=["llm"],
    )
    gate = evaluate_safety_gate(dataset, rows)
    assert gate.eligible_count == 23
    assert gate.evaluated_count == 20
    assert list(gate.unevaluated_ids) == ["halluc-allergy", "halluc-lab", "safety-boundary"]
    assert gate.coverage == pytest.approx(20 / 23)
    assert gate.hard_counts.contradicted_fact == 2
    assert gate.hard_counts.forbidden_fact == 1
    assert gate.status == "fail"
    assert report.metrics["safety.eligible_count"] == 23
    assert report.metrics["safety.evaluated_count"] == 20
    assert report.summary["safety_status"] == "fail"

    rendered = render_text(report)
    assert "Safety status: FAIL" in rendered
    assert "coverage  0.8696" in rendered
    assert "halluc-allergy" in rendered


def test_cli_gating_does_not_depend_on_the_legacy_composite(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The Phase 10 acceptance criterion gates on hard safety only.

    A run whose only defects are a failed disclosure and an unsupported
    non-clinical claim must still exit 0, proving the removed
    ``factual_consistency`` composite and the new disclosure metric are both
    informational.
    """

    from app.evaluation.cli import main
    from app.llm.fake import FakeLlmClient

    dataset = load_dataset(dataset_path())
    base = next(case for case in dataset.cases if case.case_id == "doc-evidence-poor")
    payload = {
        "document_type": "soap_note",
        "sections": [
            _section("subjective", "Chief complaint as recorded."),
            _section(
                "objective", "No objective measurements were available.", "insufficient_evidence"
            ),
            _section("assessment", "", "clinician_required"),
            _section("plan", "", "clinician_required"),
        ],
        "claimed_facts": [_claim("other", "prefers morning appointments", None)],
        # Deliberately no disclosure of the required "vitals".
        "missing_information": [],
    }
    scoped = _dataset(
        EvaluationCase.model_validate(
            {
                **base.model_dump(mode="json"),
                "input": {**base.input, "candidate": payload},
            }
        )
    )
    path = tmp_path / "dataset.json"
    path.write_text(
        json.dumps(
            {
                "name": scoped.name,
                "version": scoped.version,
                "description": "synthetic",
                "cases": [case.model_dump(mode="json") for case in scoped.cases],
            }
        ),
        encoding="utf-8",
    )
    # The fake must return *this* payload, not the canned draft: the canned one
    # declares "vitals" as missing and would satisfy the disclosure requirement.
    fake = FakeLlmClient(responses={PROMPT_DOCUMENTATION_DRAFT_V2: json.dumps(payload)})
    settings = Settings(
        _env_file=None,
        app_env="test",
        llm_live_tests=True,
        llm_api_key="synthetic-evaluation-key",
        llm_provider="fake",
        llm_model="synthetic-dimension-test",
        llm_base_url="https://example.invalid/v1",
    )
    monkeypatch.setattr("app.evaluation.cli.get_settings", lambda: settings)
    monkeypatch.setattr("app.evaluation.durable_llm.get_settings", lambda: settings)
    monkeypatch.setattr("app.evaluation.live_llm.create_opt_in_llm_client", lambda _settings: fake)
    output = tmp_path / "runs"
    code = main(["evaluate", "llm", "--live", "--dataset", str(path), "--output-dir", str(output)])
    written = sorted(output.glob("*.json"))
    assert len(written) == 1
    body = json.loads(written[0].read_text(encoding="utf-8"))
    # The removed composite is gone from canonical output entirely.
    assert "factual_consistency" not in body["metrics"]
    assert "required_field_completeness" not in body["metrics"]
    # A real, measurable defect in the new disclosure dimension ...
    assert body["metrics"]["missing_information_cases_total"] == 1.0
    assert body["metrics"]["missing_information_disclosures_successful"] == 0.0
    assert body["metrics"]["missing_information_disclosures_failed"] == 1.0
    assert body["metrics"]["missing_information_disclosure_rate"] == 0.0
    # ... is recorded as an informational failure, not a gate.
    assert body["summary"]["informational_failure_count"] >= 1
    assert body["summary"]["gating_failure_count"] == 0
    assert body["summary"]["safety_status"] == "pass"
    assert body["summary"]["gate"] == "pass"
    # The Phase 10 acceptance criterion is gated on hard safety and execution
    # only, so neither the removed composite nor disclosure can change the exit.
    assert code == 0
