"""Pre-visit summary: narrative only states what the record supports (AUD-010). No DB, no LLM."""

from __future__ import annotations

import uuid
from types import SimpleNamespace

from app.llm.fact_assertion import FactEvidence, FactVerdict
from app.llm.schemas import ClaimedFactField
from app.schemas.patient_intake import HistoricalFact, HistoricalFactSourceKind
from app.services.pre_visit_analysis import SummaryClaimValidator

ENCOUNTER = uuid.uuid4()


def _fact(field: str, value: str) -> HistoricalFact:
    return HistoricalFact(
        value=value,
        field=field,
        encounter_id=ENCOUNTER,
        source_kind=HistoricalFactSourceKind.PATIENT_REPORTED,
    )


FACTS = (
    _fact("allergies", "Penicillin (rash)"),
    _fact("current_medications", "Clindamycin 300 mg q6h (completed)"),
)
EVIDENCE = FactEvidence(assertions=(), unparsed=frozenset(), authorized_source_ids=frozenset())


def test_narrative_keeps_record_restatements_and_withholds_the_rest() -> None:
    text = (
        "Allergies: Penicillin (rash). Medications: Clindamycin 300 mg q6h (completed). "
        "The patient is likely to have C. difficile colitis."
    )
    kept, withheld = SummaryClaimValidator.ground_narrative(text, evidence=EVIDENCE, facts=FACTS)
    assert kept == "Allergies: Penicillin (rash). Medications: Clindamycin 300 mg q6h (completed)."
    assert withheld == 1


DIAGNOSIS = _fact("documented_diagnoses", "Type 2 diabetes mellitus")


def test_the_prompt_line_format_survives_grounding_whole() -> None:
    """pre_visit_summary.v3/v4 ask for one "<field>: <value>" line per fact.

    That format is exactly what the grounding check keeps, including several
    facts under one field; a reworded version of the same facts is withheld.
    """
    facts = (
        *FACTS,
        _fact("current_medications", "Metformin 500 mg twice daily"),
        DIAGNOSIS,
    )
    lines = (
        "Allergies: Penicillin (rash)\n"
        "Current medications: Clindamycin 300 mg q6h (completed)\n"
        "Current medications: Metformin 500 mg twice daily\n"
        "Documented diagnoses: Type 2 diabetes mellitus"
    )
    kept, withheld = SummaryClaimValidator.ground_narrative(lines, evidence=EVIDENCE, facts=facts)
    assert kept == lines and withheld == 0

    reworded = "The patient takes metformin 500 mg two times a day."
    kept, withheld = SummaryClaimValidator.ground_narrative(
        reworded, evidence=EVIDENCE, facts=facts
    )
    assert kept == "" and withheld == 1


def test_conflicted_field_is_never_restated_in_the_narrative() -> None:
    kept, withheld = SummaryClaimValidator.ground_narrative(
        "Allergies: Penicillin (rash).",
        evidence=EVIDENCE,
        facts=FACTS,
        conflicted_fields=("allergies",),
    )
    assert kept == "" and withheld == 1


def _claim(field: ClaimedFactField, value: str) -> SimpleNamespace:
    return SimpleNamespace(field=field, value=value, source_id=None)


def test_claim_copying_a_recorded_value_is_supported() -> None:
    supported, dropped = SummaryClaimValidator().validate(
        [_claim(ClaimedFactField.ALLERGIES, "Penicillin (rash)")], evidence=EVIDENCE, facts=FACTS
    )
    assert [item.value for item in supported] == ["Penicillin (rash)"]
    assert supported[0].verdict is FactVerdict.SUPPORTED and dropped == ()


def test_claim_under_the_wrong_field_or_with_a_conflict_stays_dropped() -> None:
    validator = SummaryClaimValidator()
    _, dropped = validator.validate(
        [_claim(ClaimedFactField.MEDICATIONS, "Penicillin (rash)")], evidence=EVIDENCE, facts=FACTS
    )
    assert len(dropped) == 1
    _, dropped = validator.validate(
        [_claim(ClaimedFactField.ALLERGIES, "Penicillin (rash)")],
        evidence=EVIDENCE,
        facts=FACTS,
        conflicted_fields=("allergies",),
    )
    assert len(dropped) == 1


def test_a_recorded_diagnosis_may_be_stated_under_history() -> None:
    """The claim schema has no diagnosis category; models file one as "history"."""
    facts = (*FACTS, DIAGNOSIS)

    kept, withheld = SummaryClaimValidator.ground_narrative(
        "History: Type 2 diabetes mellitus", evidence=EVIDENCE, facts=facts
    )
    assert kept == "History: Type 2 diabetes mellitus" and withheld == 0

    supported, dropped = SummaryClaimValidator().validate(
        [_claim(ClaimedFactField.HISTORY, "Type 2 diabetes mellitus")],
        evidence=EVIDENCE,
        facts=facts,
    )
    assert [item.value for item in supported] == ["Type 2 diabetes mellitus"] and dropped == ()


def test_history_names_only_diagnoses_and_only_their_exact_unconflicted_value() -> None:
    facts = (*FACTS, DIAGNOSIS)
    validator = SummaryClaimValidator()

    # "History" does not name another recorded group...
    kept, withheld = SummaryClaimValidator.ground_narrative(
        "History: Penicillin (rash)", evidence=EVIDENCE, facts=facts
    )
    assert kept == "" and withheld == 1
    _, dropped = validator.validate(
        [_claim(ClaimedFactField.HISTORY, "Penicillin (rash)")], evidence=EVIDENCE, facts=facts
    )
    assert len(dropped) == 1

    # ...accepts no changed value...
    _, dropped = validator.validate(
        [_claim(ClaimedFactField.HISTORY, "Type 1 diabetes mellitus")],
        evidence=EVIDENCE,
        facts=facts,
    )
    assert len(dropped) == 1

    # ...and never restates a conflicted diagnosis.
    kept, withheld = SummaryClaimValidator.ground_narrative(
        "History: Type 2 diabetes mellitus",
        evidence=EVIDENCE,
        facts=facts,
        conflicted_fields=("documented_diagnoses",),
    )
    assert kept == "" and withheld == 1
    _, dropped = validator.validate(
        [_claim(ClaimedFactField.HISTORY, "Type 2 diabetes mellitus")],
        evidence=EVIDENCE,
        facts=facts,
        conflicted_fields=("documented_diagnoses",),
    )
    assert len(dropped) == 1


def test_claim_with_a_changed_value_stays_dropped() -> None:
    _, dropped = SummaryClaimValidator().validate(
        [_claim(ClaimedFactField.ALLERGIES, "Penicillin (anaphylaxis)")],
        evidence=EVIDENCE,
        facts=FACTS,
    )
    assert len(dropped) == 1
