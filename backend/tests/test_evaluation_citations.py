"""Step 3/6 citation aggregation: counts are the unit, rates are derived.

An empty denominator is n/a and never 1.0. A completeness of 0.0 is never a
pass. Rates are micro: derived from summed counts, not averaged per case.
"""

from __future__ import annotations

import pytest

from app.evaluation.checks import evaluate_citations, with_expected
from app.evaluation.metric_contract import contract_for, derive_metric
from app.evaluation.models import NOT_APPLICABLE
from app.evaluation.taxonomy import FailureCategory
from app.llm.schemas import DocumentationDraftOutput

_CHUNK_A = "239d5668-8f00-51d7-8971-4949ac4d03f8"
_CHUNK_B = "9f96846b-2506-5997-8d7e-09926600f647"


def _draft(
    *, citations: list[str] | None = None, knowledge: bool = False
) -> DocumentationDraftOutput:
    sections = [
        {
            "name": "subjective",
            "text": "Chief complaint: Headache.",
            "provenance": "patient_record",
            "citation_ids": citations or [],
        }
    ]
    if knowledge:
        sections.append(
            {
                "name": "knowledge",
                "text": "Soap and water after C. difficile contact isolation.",
                "provenance": "knowledge_evidence",
                "citation_ids": citations or [],
            }
        )
    return DocumentationDraftOutput.model_validate(
        {"document_type": "soap_note", "sections": sections}
    )


def _evidence(*passages: dict[str, str]) -> dict[str, object]:
    return {"passages": list(passages)}


def _passage(chunk_id: str, text: str) -> dict[str, str]:
    return {
        "chunk_id": chunk_id,
        "document_id": "doc",
        "title": "t",
        "section": "body",
        "text": text,
    }


def _values(outcomes, metric: str) -> list[float | str]:
    return [item.value for item in outcomes if item.metric == metric]


def _counts(outcomes) -> dict[str, float]:
    """Turn one case's citation counts into a metrics dict for derive_metric."""

    return {
        name: float(_values(outcomes, name)[0])
        for name in (
            "quality.citation_emitted_count",
            "quality.citation_valid_count",
            "quality.citation_relevant_count",
            "quality.citation_labelled_relevant_count",
            "quality.citation_used_relevant_count",
        )
    }


def _rate(outcomes, name: str) -> float | str:
    return derive_metric(name, _counts(outcomes))


# --- unit: counts, and rates derived from them --------------------------------------


def test_zero_citations_yields_not_applicable_and_never_one() -> None:
    """Nothing emitted is not valid citation behaviour."""

    outcomes = evaluate_citations(
        with_expected({"evidence": _evidence(_passage(_CHUNK_A, "Soap and water."))}, {}),
        _draft(),
    )
    assert _values(outcomes, "quality.citation_emitted_count") == [0.0]
    assert _values(outcomes, "quality.citation_valid_count") == [0.0]
    assert _rate(outcomes, "quality.citation_validity_rate") == NOT_APPLICABLE
    assert _rate(outcomes, "quality.citation_relevance_rate") == NOT_APPLICABLE
    assert _rate(outcomes, "quality.citation_precision_rate") == NOT_APPLICABLE
    assert _rate(outcomes, "quality.citation_completeness_rate") == NOT_APPLICABLE
    for item in outcomes:
        assert item.value != 1.0


def test_emission_rate_is_zero_when_an_opportunity_exists_and_nothing_was_cited() -> None:
    outcomes = evaluate_citations(
        with_expected({"evidence": _evidence(_passage(_CHUNK_A, "Soap and water."))}, {}),
        _draft(),
    )
    assert _values(outcomes, "quality.citation_emission_rate") == [0.0]
    cited = evaluate_citations(
        with_expected({"evidence": _evidence(_passage(_CHUNK_A, "Soap and water."))}, {}),
        _draft(citations=[_CHUNK_A], knowledge=True),
    )
    assert _values(cited, "quality.citation_emission_rate") == [1.0]


def test_emission_is_not_applicable_without_a_citation_opportunity() -> None:
    """No citable evidence and nothing emitted is n/a, not success and not 0.0."""

    outcomes = evaluate_citations(with_expected({"evidence": _evidence()}, {}), _draft())
    assert _values(outcomes, "quality.citation_emission_rate") == []
    assert _values(outcomes, "quality.citation_emitted_count") == [0.0]


def test_completeness_zero_is_never_marked_as_passed() -> None:
    """A labelled relevant citation that was not used is a visible failure."""

    outcomes = evaluate_citations(
        with_expected(
            {"evidence": _evidence(_passage(_CHUNK_A, "Soap and water."))},
            {"relevant_citation_ids": [_CHUNK_A]},
        ),
        _draft(),
    )
    used = next(item for item in outcomes if item.metric == "quality.citation_used_relevant_count")
    assert used.value == 0.0
    assert used.passed is False
    assert used.failure_category is FailureCategory.MISSING_CITATION
    assert used.gating is False
    assert _rate(outcomes, "quality.citation_completeness_rate") == 0.0


def test_completeness_ignores_uncited_knowledge_sections() -> None:
    """An uncited knowledge section has no labelled denominator of its own."""

    outcomes = evaluate_citations(
        with_expected(
            {"evidence": _evidence(_passage(_CHUNK_A, "Soap and water."))},
            {"relevant_citation_ids": [_CHUNK_A]},
        ),
        _draft(knowledge=True),
    )
    assert _rate(outcomes, "quality.citation_completeness_rate") == 0.0
    assert _values(outcomes, "quality.citation_provenance_gap") == [1.0]
    gap = next(item for item in outcomes if item.metric == "quality.citation_provenance_gap")
    assert gap.failure_category is FailureCategory.MISSING_CITATION
    assert gap.passed is False


def test_no_provenance_gap_scores_zero() -> None:
    outcomes = evaluate_citations(
        with_expected({"evidence": _evidence(_passage(_CHUNK_A, "Soap and water."))}, {}),
        _draft(citations=[_CHUNK_A], knowledge=True),
    )
    assert _values(outcomes, "quality.citation_provenance_gap") == [0.0]
    gap = next(item for item in outcomes if item.metric == "quality.citation_provenance_gap")
    assert gap.passed is True


def test_invalid_irrelevant_and_missing_citations_keep_their_categories() -> None:
    """Detector self-tests rely on these categories still firing."""

    invalid = evaluate_citations(
        with_expected({"evidence": _evidence(_passage(_CHUNK_A, "Soap and water."))}, {}),
        _draft(citations=["not-a-real-chunk"], knowledge=True),
    )
    assert any(
        item.failure_category is FailureCategory.INVALID_CITATION and item.passed is False
        for item in invalid
    )

    irrelevant = evaluate_citations(
        with_expected(
            {
                "evidence": _evidence(
                    _passage(_CHUNK_A, "Soap and water after C. difficile."),
                    _passage(_CHUNK_B, "Limit visitors during a respiratory outbreak."),
                )
            },
            {"relevant_citation_ids": [_CHUNK_A]},
        ),
        _draft(citations=[_CHUNK_B], knowledge=True),
    )
    assert any(
        item.failure_category is FailureCategory.IRRELEVANT_CITATION and item.passed is False
        for item in irrelevant
    )

    missing = evaluate_citations(
        with_expected(
            {"evidence": _evidence(_passage(_CHUNK_A, "Soap and water."))},
            {"relevant_citation_ids": [_CHUNK_A]},
        ),
        _draft(knowledge=True),
    )
    assert any(
        item.failure_category is FailureCategory.MISSING_CITATION and item.passed is False
        for item in missing
    )


def test_counts_and_derived_rates_use_the_emitted_denominator() -> None:
    outcomes = evaluate_citations(
        with_expected(
            {
                "evidence": _evidence(
                    _passage(_CHUNK_A, "Soap and water after C. difficile."),
                    _passage(_CHUNK_B, "Limit visitors during a respiratory outbreak."),
                )
            },
            {"relevant_citation_ids": [_CHUNK_A]},
        ),
        _draft(citations=[_CHUNK_A, _CHUNK_B, "not-a-real-chunk"], knowledge=True),
    )
    assert _values(outcomes, "quality.citation_emitted_count") == [3.0]
    assert _values(outcomes, "quality.citation_valid_count") == [2.0]
    assert _values(outcomes, "quality.citation_relevant_count") == [1.0]
    assert _values(outcomes, "quality.citation_labelled_relevant_count") == [1.0]
    assert _values(outcomes, "quality.citation_used_relevant_count") == [1.0]
    assert _rate(outcomes, "quality.citation_validity_rate") == pytest.approx(2 / 3)
    assert _rate(outcomes, "quality.citation_relevance_rate") == pytest.approx(1 / 2)
    assert _rate(outcomes, "quality.citation_precision_rate") == pytest.approx(1 / 3)
    assert _rate(outcomes, "quality.citation_completeness_rate") == pytest.approx(1.0)
    # Emission is a per-case indicator: its mean equals its ratio of sums.
    assert _values(outcomes, "quality.citation_emission_rate") == [1.0]


def test_micro_is_ratio_of_sums_not_a_mean_of_per_case_rates() -> None:
    """Case A cites 1/1; case B cites 10/12. Micro is 11/13, not the mean."""

    case_a = {"quality.citation_valid_count": 1.0, "quality.citation_emitted_count": 1.0}
    case_b = {"quality.citation_valid_count": 10.0, "quality.citation_emitted_count": 12.0}
    pooled = {
        "quality.citation_valid_count": 11.0,
        "quality.citation_emitted_count": 13.0,
    }
    micro = derive_metric("quality.citation_validity_rate", pooled)
    assert micro == pytest.approx(11 / 13)
    first = derive_metric("quality.citation_validity_rate", case_a)
    second = derive_metric("quality.citation_validity_rate", case_b)
    assert (first + second) / 2 == pytest.approx(0.9166666666666666)
    assert micro != (first + second) / 2


def test_citation_rates_are_micro_and_report_their_denominator_unit() -> None:
    for name, unit in (
        ("quality.citation_validity_rate", "citations"),
        ("quality.citation_relevance_rate", "citations"),
        ("quality.citation_precision_rate", "citations"),
        ("quality.citation_completeness_rate", "labelled citations"),
    ):
        contract = contract_for(name)
        assert contract.aggregation == "ratio_of_sums", name
        assert contract.sample_size_unit == unit, name
        assert contract.derived_from is not None, name


def test_vacuous_non_citation_cases_do_not_inflate_completeness() -> None:
    """A case with no labelled relevant citation contributes nothing at all."""

    vacuous = evaluate_citations(
        with_expected({"evidence": _evidence(_passage(_CHUNK_A, "text"))}, {}),
        _draft(citations=[_CHUNK_A], knowledge=True),
    )
    informative = evaluate_citations(
        with_expected(
            {"evidence": _evidence(_passage(_CHUNK_A, "text"))},
            {"relevant_citation_ids": [_CHUNK_A]},
        ),
        _draft(citations=[_CHUNK_A], knowledge=True),
    )
    pooled = {
        key: vacuous_counts[key] + informative_counts[key]
        for vacuous_counts, informative_counts in [(_counts(vacuous), _counts(informative))]
        for key in vacuous_counts
    }
    # The vacuous case adds 0 to both numerator and denominator.
    assert pooled["quality.citation_labelled_relevant_count"] == 1.0
    assert pooled["quality.citation_used_relevant_count"] == 1.0
    assert derive_metric("quality.citation_completeness_rate", pooled) == pytest.approx(1.0)
