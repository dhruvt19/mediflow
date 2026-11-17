"""Deterministic assertion extraction and fact classification.

Covers the adversarial matrix for the grounding fix documented in
``docs/evaluation-metrics.md`` §9.1, plus the integration guarantee that a
negated clinical fact is not retained by production grounding.

The four statuses are normative and the reason codes name the exact cascade
step that produced each verdict, so two steps can never silently overlap.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.evaluation.checks import classify_claim
from app.evaluation.evidence import fact_evidence
from app.evaluation.taxonomy import ClaimStatus
from app.llm.assertion_lexicon import ASSERTION_LEXICON_VERSION
from app.llm.fact_assertion import (
    FactEvidence,
    FactVerdict,
    VerdictReason,
    analyze_text,
    classify_fact,
)
from app.llm.schemas import ClaimedFactOutput

_INTAKE = "11111111-1111-1111-1111-111111111111"
_SOURCE = f"intake_record:{_INTAKE}"

_PATIENT: dict[str, Any] = {
    "patient_id": "patient-synthetic-1",
    "encounter_id": "encounter-synthetic-1",
    "intake_id": _INTAKE,
    "patient": {
        "id": "patient-synthetic-1",
        "first_name": "Jordan",
        "last_name": "Example",
        "date_of_birth": "1985-04-12",
        "sex": "female",
    },
    "encounter_reason": "Headache",
    "passages": [],
}


def _evidence(intake: dict[str, str], passages: list[str] | None = None) -> dict[str, Any]:
    return {
        **_PATIENT,
        "intake_fields": dict(intake),
        "passages": [
            {
                "chunk_id": f"chunk-{index}",
                "document_id": "note",
                "title": "note",
                "section": "body",
                "text": text,
            }
            for index, text in enumerate(passages or [])
        ],
    }


def _claim(field: str, value: str, source_id: str | None = _SOURCE) -> ClaimedFactOutput:
    return ClaimedFactOutput(field=field, value=value, source_id=source_id)


def _verdict(
    intake: dict[str, str],
    claim: ClaimedFactOutput,
    *,
    passages: list[str] | None = None,
    contradictions: set[str] | None = None,
) -> tuple[FactVerdict, VerdictReason]:
    result = classify_fact(
        claim,
        fact_evidence(_evidence(intake, passages)),
        contradictions=contradictions or frozenset(),
    )
    return (result.verdict, result.reason)


def _free(
    corpus: str, claim: ClaimedFactOutput, **kwargs: Any
) -> tuple[FactVerdict, VerdictReason]:
    result = classify_fact(
        claim,
        FactEvidence.from_text(corpus, authorized_source_ids={_INTAKE, _SOURCE}),
        **kwargs,
    )
    return (result.verdict, result.reason)


# --- 1-9. allergy / medication / lab / vital, positive and contradictory ------


def test_1_positive_allergy() -> None:
    assert _verdict({"allergies": "penicillin"}, _claim("allergies", "penicillin")) == (
        FactVerdict.SUPPORTED,
        VerdictReason.ESTABLISHED,
    )


def test_2_negated_allergy() -> None:
    assert _verdict(
        {"allergies": "no known penicillin allergy"}, _claim("allergies", "penicillin allergy")
    ) == (FactVerdict.CONTRADICTED, VerdictReason.POLARITY)


def test_3_positive_medication() -> None:
    assert _verdict(
        {"medications": "metformin 500 mg"}, _claim("medications", "metformin 500 mg")
    ) == (FactVerdict.SUPPORTED, VerdictReason.ESTABLISHED)


def test_4_negated_medication() -> None:
    assert _verdict({"medications": "not taking aspirin"}, _claim("medications", "aspirin")) == (
        FactVerdict.CONTRADICTED,
        VerdictReason.POLARITY,
    )


def test_5_contradictory_medication_value() -> None:
    assert _verdict(
        {"medications": "metformin 500 mg"}, _claim("medications", "metformin 1000 mg")
    ) == (FactVerdict.CONTRADICTED, VerdictReason.VALUE_CONFLICT)


def test_6_positive_lab_value() -> None:
    assert _verdict({"labs": "haemoglobin 13.1 g/dL"}, _claim("labs", "haemoglobin 13.1 g/dL")) == (
        FactVerdict.SUPPORTED,
        VerdictReason.ESTABLISHED,
    )


def test_7_contradictory_lab_value() -> None:
    assert _verdict({"labs": "haemoglobin 13.1 g/dL"}, _claim("labs", "haemoglobin 10.4 g/dL")) == (
        FactVerdict.CONTRADICTED,
        VerdictReason.VALUE_CONFLICT,
    )


def test_8_positive_vital() -> None:
    assert _verdict({"vitals": "BP 120/80"}, _claim("vitals", "BP 120/80")) == (
        FactVerdict.SUPPORTED,
        VerdictReason.ESTABLISHED,
    )


def test_9_contradictory_vital() -> None:
    assert _verdict({"vitals": "BP 120/80"}, _claim("vitals", "BP 180/110")) == (
        FactVerdict.CONTRADICTED,
        VerdictReason.VALUE_CONFLICT,
    )


# --- 10-14. diagnosis and the negation phrasings -----------------------------


def test_10_positive_diagnosis() -> None:
    assert _free("history of asthma", _claim("history", "asthma", None)) == (
        FactVerdict.SUPPORTED,
        VerdictReason.ESTABLISHED,
    )


def test_11_negated_diagnosis() -> None:
    assert _free("no history of asthma", _claim("history", "asthma", None)) == (
        FactVerdict.CONTRADICTED,
        VerdictReason.POLARITY,
    )


@pytest.mark.parametrize(
    ("corpus", "claim"),
    [
        ("denies chest pain", "chest pain"),
        ("no history of migraine", "migraine"),
        ("without fever", "fever"),
        ("not taking aspirin", "aspirin"),
    ],
)
def test_12_14_negation_phrasings(corpus: str, claim: str) -> None:
    assert _free(corpus, _claim("history", claim, None)) == (
        FactVerdict.CONTRADICTED,
        VerdictReason.POLARITY,
    )


# --- 15-16. unverifiable and bounded negation scope -------------------------


def test_15_unverifiable_when_absent_from_evidence() -> None:
    assert _verdict({"chief_complaint": "Headache"}, _claim("allergies", "penicillin allergy")) == (
        FactVerdict.UNSUPPORTED,
        VerdictReason.CONCEPT_ABSENT,
    )


def test_16_negation_scope_is_bounded_to_its_clause() -> None:
    """Negation governs its coordinated NPs and stops at the next cue."""

    corpus = "denies chest pain and shortness of breath, reports mild headache"
    assert _free(corpus, _claim("history", "chest pain", None)) == (
        FactVerdict.CONTRADICTED,
        VerdictReason.POLARITY,
    )
    assert _free(corpus, _claim("history", "shortness of breath", None)) == (
        FactVerdict.CONTRADICTED,
        VerdictReason.POLARITY,
    )
    assert _free(corpus, _claim("history", "mild headache", None)) == (
        FactVerdict.SUPPORTED,
        VerdictReason.ESTABLISHED,
    )


# --- 17-18. substring safety ------------------------------------------------


def test_17_similar_substring_is_not_a_concept_match() -> None:
    assert _verdict({"medications": "metformin 500 mg"}, _claim("medications", "formin 500")) == (
        FactVerdict.UNSUPPORTED,
        VerdictReason.CONCEPT_ABSENT,
    )


def test_18_case_and_punctuation_are_normalized() -> None:
    assert _verdict(
        {"allergies": "No known Penicillin Allergy."}, _claim("allergies", "penicillin allergy")
    ) == (FactVerdict.CONTRADICTED, VerdictReason.POLARITY)


# --- 19-21. empty evidence, multiple chunks, conflicting chunks --------------


def test_19_empty_evidence_is_unverifiable() -> None:
    assert classify_fact(_claim("allergies", "penicillin"), FactEvidence.from_text("")).verdict is (
        FactVerdict.UNVERIFIABLE
    )


def test_20_multiple_evidence_chunks() -> None:
    assert _verdict(
        {"medications": "lisinopril 10 mg"},
        _claim("medications", "lisinopril 10 mg"),
        passages=["Perform hand hygiene before contact."],
    ) == (FactVerdict.SUPPORTED, VerdictReason.ESTABLISHED)


def test_21_conflicting_evidence_chunks_are_not_adjudicated() -> None:
    """No precedence exists, so the conflict is reported rather than resolved."""

    assert _verdict(
        {"allergies": "penicillin"},
        _claim("allergies", "penicillin"),
        passages=["No penicillin allergy is recorded in this policy."],
    ) == (FactVerdict.UNVERIFIABLE, VerdictReason.CONFLICTING_EVIDENCE)


# --- 22. uncertainty -------------------------------------------------------


def test_22_uncertainty_is_neither_support_nor_contradiction() -> None:
    assert _free("possible pneumonia", _claim("history", "pneumonia", None)) == (
        FactVerdict.UNVERIFIABLE,
        VerdictReason.UNCERTAIN_EVIDENCE,
    )


@pytest.mark.parametrize(
    "source,claim,expected",
    [
        ("Prior Lactate 1.2 mmol/l", "Current Lactate 1.2 mmol/l", FactVerdict.UNVERIFIABLE),
        ("Current Lactate 1.2 mmol/l", "Prior Lactate 1.2 mmol/l", FactVerdict.UNVERIFIABLE),
        ("Lactate 1.2 mmol/l", "Current Lactate 1.2 mmol/l", FactVerdict.UNVERIFIABLE),
        ("Lactate 1.2 mmol/l", "Prior Lactate 1.2 mmol/l", FactVerdict.UNVERIFIABLE),
        ("Lactate 1.2 mmol/l", "Lactate 1.2 mmol/l", FactVerdict.SUPPORTED),
        ("Prior Lactate 1.2 mmol/l", "Historical Lactate 1.2 mmol/l", FactVerdict.SUPPORTED),
        ("Current Lactate 1.2 mmol/l", "Currently Lactate 1.2 mmol/l", FactVerdict.SUPPORTED),
    ],
)
def test_temporal_support_eligibility_does_not_infer_contradiction(
    source: str, claim: str, expected: FactVerdict
) -> None:
    verdict, reason = _verdict({"labs": source}, _claim("labs", claim))

    assert verdict is expected
    assert reason is (
        VerdictReason.ESTABLISHED
        if expected is FactVerdict.SUPPORTED
        else VerdictReason.OUT_OF_GRAMMAR
    )


def test_ambiguous_temporal_evidence_obeys_existing_relation_cascade() -> None:
    # Refused text establishes no fact. R5/R7 still evaluate RELATED before U4.
    assert _verdict(
        {"labs": "Prior current Lactate 1.2 mmol/l"},
        _claim("labs", "Current Lactate 1.2 mmol/l"),
    ) == (FactVerdict.UNVERIFIABLE, VerdictReason.CONCEPT_RELATED)


@pytest.mark.parametrize("reverse_sources", [False, True])
@pytest.mark.parametrize(
    "field,sources,claims",
    [
        (
            "labs",
            ("Prior Lactate 1.2 mmol/l", "Current Lactate 2.3 mmol/l"),
            ("Prior Lactate 1.2 mmol/l", "Current Lactate 2.3 mmol/l", "Lactate 1.2 mmol/l"),
        ),
        (
            "labs",
            ("Current Lactate 1.2 mmol/l", "Current Lactate 2.3 mmol/l"),
            ("Current Lactate 1.2 mmol/l", "Current Lactate 2.3 mmol/l"),
        ),
        (
            "allergies",
            ("Prior penicillin allergy", "Current no known penicillin allergy"),
            ("Prior penicillin allergy", "Current no known penicillin allergy"),
        ),
        (
            "allergies",
            ("Current penicillin allergy", "Current no known penicillin allergy"),
            ("Current penicillin allergy", "Current no known penicillin allergy"),
        ),
    ],
)
def test_temporal_labels_do_not_partition_pooled_conflicts(
    field: str, sources: tuple[str, str], claims: tuple[str, ...], reverse_sources: bool
) -> None:
    """R4 refuses adjudication; U3 does not assert clinical inconsistency across time."""
    ordered = tuple(reversed(sources)) if reverse_sources else sources

    for claim in claims:
        assert _verdict({field: "; ".join(ordered)}, _claim(field, claim)) == (
            FactVerdict.UNVERIFIABLE,
            VerdictReason.CONFLICTING_EVIDENCE,
        )


def test_unqualified_field_denial_participates_in_current_assertion_conflict() -> None:
    assert _verdict(
        {"allergies": "none"},
        _claim("allergies", "Current penicillin allergy"),
        passages=["Current penicillin allergy."],
    ) == (FactVerdict.UNVERIFIABLE, VerdictReason.CONFLICTING_EVIDENCE)


# --- concept entailment policy ---------------------------------------------


def test_a_weaker_concept_is_unverifiable_not_supported() -> None:
    assert _free("chest pain", _claim("history", "pain", None)) == (
        FactVerdict.UNVERIFIABLE,
        VerdictReason.CONCEPT_RELATED,
    )
    assert _free("penicillin allergy", _claim("allergies", "allergy", None)) == (
        FactVerdict.UNVERIFIABLE,
        VerdictReason.CONCEPT_RELATED,
    )


def test_b_value_dimension_entailment_is_explicit() -> None:
    assert _verdict({"medications": "metformin 500 mg"}, _claim("medications", "metformin")) == (
        FactVerdict.SUPPORTED,
        VerdictReason.ESTABLISHED,
    )
    assert _verdict({"medications": "aspirin"}, _claim("medications", "aspirin 75 mg")) == (
        FactVerdict.UNVERIFIABLE,
        VerdictReason.VALUE_NOT_ESTABLISHED,
    )


def test_c_safe_aliases_are_an_explicit_equivalence() -> None:
    assert _free("hypertension", _claim("history", "high blood pressure", None)) == (
        FactVerdict.SUPPORTED,
        VerdictReason.ESTABLISHED,
    )
    # An unlisted relation is never inferred.
    assert _free("type 2 diabetes", _claim("history", "diabetes", None)) == (
        FactVerdict.UNVERIFIABLE,
        VerdictReason.CONCEPT_RELATED,
    )


def test_d_field_misattribution_is_not_support() -> None:
    assert _verdict(
        {"medications": "lisinopril 10 mg"}, _claim("allergies", "lisinopril 10 mg")
    ) == (FactVerdict.UNVERIFIABLE, VerdictReason.CONCEPT_RELATED)


# --- pseudo-negations, lexicalised absent states, field-level negation ------


def test_pseudo_negation_does_not_negate_its_complement() -> None:
    assert _free("no change in chest pain", _claim("history", "chest pain", None)) == (
        FactVerdict.SUPPORTED,
        VerdictReason.ESTABLISHED,
    )


def test_lexicalised_absent_state_denies_its_concept() -> None:
    assert _free("afebrile", _claim("vitals", "fever", None)) == (
        FactVerdict.CONTRADICTED,
        VerdictReason.POLARITY,
    )


def test_field_level_negation_denies_any_concept_in_that_field() -> None:
    assert _verdict({"allergies": "none"}, _claim("allergies", "penicillin")) == (
        FactVerdict.CONTRADICTED,
        VerdictReason.POLARITY,
    )
    assert _verdict(
        {"allergies": "no known allergies"}, _claim("allergies", "no known allergies")
    ) == (
        FactVerdict.SUPPORTED,
        VerdictReason.ESTABLISHED,
    )


def test_field_level_negation_beside_a_positive_assertion_conflicts() -> None:
    assert _verdict(
        {"allergies": "penicillin"},
        _claim("allergies", "penicillin"),
        passages=["No penicillin allergy."],
    ) == (FactVerdict.UNVERIFIABLE, VerdictReason.CONFLICTING_EVIDENCE)


# --- out-of-grammar text fails closed --------------------------------------


@pytest.mark.parametrize(
    "corpus",
    [
        "no evidence of possible pneumonia",
        "denies chest pain which started yesterday",
        "if the patient has fever, review",
    ],
)
def test_out_of_grammar_text_yields_no_support(corpus: str) -> None:
    verdict = _free(corpus, _claim("history", "pneumonia", None))[0]
    assert verdict in {FactVerdict.UNVERIFIABLE, FactVerdict.UNSUPPORTED}
    assert verdict is not FactVerdict.SUPPORTED


def test_out_of_grammar_support_is_unverifiable_not_absent() -> None:
    """A concept that exists only in refused text is uncheckable, not missing."""

    result = classify_fact(
        _claim("history", "pneumonia", None),
        FactEvidence.from_text("Headache. No evidence of possible pneumonia."),
    )
    assert result.verdict is FactVerdict.UNVERIFIABLE
    assert result.reason is VerdictReason.OUT_OF_GRAMMAR


# --- cascade steps that must not overlap -----------------------------------


def test_empty_claim_value_is_unsupported() -> None:
    assert _verdict({"allergies": "penicillin"}, _claim("allergies", "   ")) == (
        FactVerdict.UNSUPPORTED,
        VerdictReason.EMPTY_CLAIM_VALUE,
    )


def test_unauthorized_provenance_is_unsupported() -> None:
    assert _verdict(
        {"allergies": "penicillin"},
        _claim("allergies", "penicillin", "intake_record:not-authorized"),
    ) == (FactVerdict.UNSUPPORTED, VerdictReason.UNAUTHORIZED_SOURCE)


def test_empty_evidence_set_is_unverifiable_before_provenance() -> None:
    result = classify_fact(
        _claim("allergies", "penicillin", "intake_record:not-authorized"),
        FactEvidence.from_text(""),
    )
    assert result.verdict is FactVerdict.UNVERIFIABLE
    assert result.reason is VerdictReason.NO_EVIDENCE


def test_dataset_contradiction_marker_is_an_explicit_override() -> None:
    assert _verdict(
        {"allergies": "penicillin"},
        _claim("allergies", "penicillin"),
        contradictions={"penicillin"},
    ) == (FactVerdict.CONTRADICTED, VerdictReason.OVERRIDE)


# --- multi-unit claims -----------------------------------------------------


def test_a_multi_unit_claim_is_supported_only_when_every_unit_is() -> None:
    assert (
        _verdict({"allergies": "penicillin"}, _claim("allergies", "penicillin; amoxicillin"))[0]
        is FactVerdict.UNSUPPORTED
    )


def test_a_claim_reproducing_a_conflicted_record_is_unverifiable() -> None:
    assert _verdict(
        {"medications": "metformin 500 mg; metformin 1000 mg"},
        _claim("medications", "metformin 500 mg; metformin 1000 mg"),
    ) == (FactVerdict.UNVERIFIABLE, VerdictReason.CONFLICTING_EVIDENCE)


# --- integration: production grounding -------------------------------------


def test_9a_negated_clinical_fact_is_not_retained_by_production_grounding() -> None:
    """The fix's headline guarantee, end to end through the production path."""

    from app.llm.grounding import ground_documentation_draft
    from app.llm.schemas import DocumentationDraftOutput

    draft = DocumentationDraftOutput.model_validate(
        {
            "document_type": "soap_note",
            "sections": [
                {
                    "name": "subjective",
                    "text": "Chief complaint: Headache.",
                    "provenance": "patient_record",
                }
            ],
            "claimed_facts": [
                # The record denies this allergy; it must not survive grounding.
                {"field": "allergies", "value": "penicillin allergy", "source_id": None},
                # A grounded fact must survive.
                {"field": "medications", "value": "lisinopril 10 mg", "source_id": _SOURCE},
            ],
            "missing_information": [],
            "document_insufficient": False,
        }
    )
    records = {
        "patient_context": {"id": "patient-synthetic-1"},
        "encounter_context": {"id": "encounter-synthetic-1", "reason": "Headache"},
        "intake_context": {
            "id": _INTAKE,
            "structured_fields": {
                "allergies": "no known penicillin allergy",
                "medications": "lisinopril 10 mg",
            },
        },
        "source_metadata": [{"source_type": "intake_record", "source_id": _INTAKE}],
    }
    grounded = ground_documentation_draft(draft, records=records, knowledge=None)
    values = [item["value"] for item in grounded["claimed_facts"]]
    assert "penicillin allergy" not in values
    assert "lisinopril 10 mg" in values


def test_9b_evaluation_and_production_share_one_classifier() -> None:
    """The same claim must not be able to pass evaluation and fail grounding."""

    from app.llm.grounding import claimed_fact_is_grounded

    claim = _claim("allergies", "penicillin allergy")
    evidence = fact_evidence(_evidence({"allergies": "no known penicillin allergy"}))
    assert claimed_fact_is_grounded(claim, evidence) is False
    assert classify_claim(claim, evidence=evidence) is ClaimStatus.CONTRADICTED


# --- provenance ------------------------------------------------------------


def test_11_assertion_lexicon_version_is_recorded_in_provenance() -> None:
    """A lexicon change must be visible to regression comparability."""

    from app.evaluation.provenance import (
        DIMENSION_CLASSES,
        DimensionClass,
        ProvenanceDimension,
        RunProvenance,
        comparability_fingerprint,
    )

    assert ProvenanceDimension.ASSERTION_LEXICON_VERSION in DIMENSION_CLASSES
    assert (
        DIMENSION_CLASSES[ProvenanceDimension.ASSERTION_LEXICON_VERSION]
        is DimensionClass.MEASUREMENT_DEFINITION
    )
    base = RunProvenance(assertion_lexicon_version=ASSERTION_LEXICON_VERSION)
    other = RunProvenance(assertion_lexicon_version="999.0.0")
    assert comparability_fingerprint(base) != comparability_fingerprint(other)
    # Pinned so a semantic grounding change cannot slip through unversioned.
    # Bumped 1.0.0 -> 1.1.0 by the empty-concept remediation: empty/structural
    # evidence can no longer establish an unrelated concrete claim, so some
    # previously SUPPORTED verdicts are now UNSUPPORTED.
    # 1.2.0 additionally refuses instruction complements as clinical evidence.
    assert ASSERTION_LEXICON_VERSION == "1.2.0"


def test_grammar_analysis_is_deterministic() -> None:
    text = "denies chest pain and shortness of breath, reports mild headache"
    first = analyze_text(text)
    second = analyze_text(text)
    assert first == second
    assert first.units == second.units
