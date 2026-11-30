"""Record entries restated word for word survive grounding; everything else stays withheld.

Regression for the live C. difficile draft (independent audit AUD-001): the
model copied the intake correctly, but the claim splitter cut "C. difficile"
in two and the assertion grammar could not read any of the restated entries,
so the stored Subjective became "Hospital inpatient, shared room. difficile
infection." No provider is called.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.evaluation.evidence import records_from_evidence
from app.llm.grounding import ground_documentation_draft
from app.llm.patient_grounding import PatientRecordGroundingValidator
from app.llm.schemas import DocumentationDraftOutput
from app.llm.sentences import split_claims

INTAKE_ID = "14d11b0a-73f0-46ac-80ad-ab4ec8bbf4c8"
SOURCE = f"intake_record:{INTAKE_ID}"
RECORD_FALLBACK = (
    "Insufficient evidence in the available patient record; clinician review required."
)
CDIFF = {
    "chief_complaint": (
        "Six watery stools daily for 4 days after a clindamycin course; "
        "suspected C. difficile infection"
    ),
    "allergies": "Penicillin (rash)",
    "medications": "Clindamycin 300 mg q6h (completed)",
    "notes": "Hospital inpatient, shared room",
}
INTERVIEW = {
    "chief_complaint": "Dry cough and wheeze for five days, worse at night",
    "symptom_onset": "It started five days ago, on Saturday evening.",
    "known_allergies": "I am allergic to penicillin, I get a rash.",
    "current_medications": "Salbutamol inhaler two puffs when needed.",
    "associated_symptoms": "No fever. Mild chest tightness.",
}


def _records(fields: dict[str, str], *, last_name: str = "Verma") -> Any:
    return records_from_evidence(
        {
            "patient_id": "patient-synthetic",
            "encounter_id": "encounter-synthetic",
            "intake_id": INTAKE_ID,
            "patient": {"id": "patient-synthetic", "first_name": "Asha", "last_name": last_name},
            "encounter_reason": "Follow-up visit",
            "intake_fields": fields,
            "passages": [],
        }
    )


def _subjective(fields: dict[str, str], text: str, *, sources: list[str] | None = None) -> str:
    draft = DocumentationDraftOutput.model_validate(
        {
            "document_type": "soap_note",
            "sections": [
                {
                    "name": "subjective",
                    "text": text,
                    "provenance": "patient_record",
                    "citation_ids": [],
                    "patient_source_ids": [SOURCE] if sources is None else sources,
                }
            ],
        }
    )
    grounded = ground_documentation_draft(draft, records=_records(fields), knowledge=None)
    return next(item for item in grounded["sections"] if item["name"] == "subjective")["text"]


def test_captured_live_draft_is_preserved_in_full() -> None:
    text = (
        "Hospital inpatient, shared room. Allergies: Penicillin (rash). "
        "Medications: Clindamycin 300 mg q6h (completed). Chief complaint: Six watery "
        "stools daily for 4 days after a clindamycin course; suspected C. difficile infection."
    )
    assert _subjective(CDIFF, text) == text


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "Suspected C. difficile infection. Stable.",
            ["Suspected C. difficile infection.", "Stable."],
        ),
        ("Seen by Dr. Rao. Improving.", ["Seen by Dr. Rao.", "Improving."]),
        ("Temp 37.8 C. No rash.", ["Temp 37.8 C. No rash."]),
        ("Use e.g. a spacer. Done.", ["Use e.g. a spacer.", "Done."]),
        ("Pain for approx. two days. Better.", ["Pain for approx. two days.", "Better."]),
        ("No fever; cough. Wheeze!", ["No fever; cough.", "Wheeze!"]),
        # A unit is not an initial: the second measurement must be judged alone.
        (
            "Base excess -3.2mmol/l. Lactate 7.7mmol/l.",
            ["Base excess -3.2mmol/l.", "Lactate 7.7mmol/l."],
        ),
    ],
)
def test_splitter_never_cuts_initials_abbreviations_or_decimals(text, expected) -> None:
    assert split_claims(text) == expected


@pytest.mark.parametrize(
    "claim",
    [
        "Chief complaint: Dry cough and wheeze for five days, worse at night.",
        "Symptom onset: It started five days ago, on Saturday evening.",
        "Known allergies: I am allergic to penicillin, I get a rash.",
        "Allergies: I am allergic to penicillin, I get a rash.",
        "Medications: Salbutamol inhaler two puffs when needed.",
        "Associated symptoms: No fever. Mild chest tightness.",
    ],
)
def test_verbatim_labelled_entry_is_supported(claim) -> None:
    validator = PatientRecordGroundingValidator(_records(INTERVIEW))
    assert validator.classify(claim, [SOURCE]).is_supported


@pytest.mark.parametrize(
    "claim",
    [
        "Associated symptoms: Fever.",  # negation dropped
        "Known allergies: I am not allergic to penicillin, I get a rash.",  # negation added
        "Allergies: Salbutamol inhaler two puffs when needed.",  # another field's value
        "Medications: I am allergic to penicillin, I get a rash.",  # mislabelled entry
        "Chief complaint: Dry cough and wheeze for five days.",  # truncated entry
        "Penicillin.",  # too short to be self-describing
        "The patient reports a dry cough and wheeze.",  # paraphrase is not verbatim
        "Associated symptoms: Mild chest tightness.",  # one sentence lifted from an entry
    ],
)
def test_altered_or_mislabelled_entry_stays_withheld(claim) -> None:
    validator = PatientRecordGroundingValidator(_records(INTERVIEW))
    assert not validator.classify(claim, [SOURCE]).is_supported


@pytest.mark.parametrize("label", ["Reason for encounter", "Reason for visit", "Reason"])
def test_encounter_reason_restated_under_its_label_is_supported(label) -> None:
    validator = PatientRecordGroundingValidator(_records(INTERVIEW))
    assert validator.classify(f"{label}: Follow-up visit.", []).is_supported
    assert not validator.classify(f"{label}: Emergency admission.", []).is_supported


@pytest.mark.parametrize(
    "sources",
    [["patient_record:invented"], ["patient-synthetic"], ["encounter:encounter-synthetic"]],
)
def test_model_source_labels_neither_add_nor_remove_verbatim_support(sources) -> None:
    # Live drafts cited the patient/encounter or an invented source type for intake text.
    validator = PatientRecordGroundingValidator(_records(INTERVIEW))
    claim = "Known allergies: I am allergic to penicillin, I get a rash."
    assert validator.classify(claim, sources).is_supported
    assert not validator.classify("Known allergies: Sulfa drugs.", sources).is_supported


def test_conflicted_field_is_never_restated() -> None:
    fields = {"chief_complaint": "Rash", "allergies": "Penicillin; no known allergies"}
    validator = PatientRecordGroundingValidator(_records(fields))
    claim = "Allergies: Penicillin; no known allergies."
    assert not validator.classify(claim, [SOURCE]).is_supported
    assert _subjective(fields, claim) == RECORD_FALLBACK


def test_judgment_sections_do_not_keep_restated_entries() -> None:
    validator = PatientRecordGroundingValidator(_records(CDIFF))
    claim = "Allergies: Penicillin (rash)."
    assert validator.supports(claim, [SOURCE])
    assert not validator.supports(claim, [SOURCE], verbatim=False)


def test_unverifiable_neighbour_is_withheld_without_losing_verbatim_entries() -> None:
    text = "Allergies: Penicillin (rash). Has a family history of colon cancer."
    assert _subjective(CDIFF, text) == "Allergies: Penicillin (rash)."


def test_multi_sentence_entry_restated_in_full_is_kept_as_one_unit() -> None:
    text = (
        "Chief complaint: Dry cough and wheeze for five days, worse at night. "
        "Associated symptoms: No fever. Mild chest tightness. "
        "Known allergies: I am allergic to penicillin, I get a rash."
    )
    assert _subjective(INTERVIEW, text) == text


def test_entry_split_over_lines_under_the_same_label_is_kept() -> None:
    # Captured live shape: one entry written as two lines under one label.
    text = (
        "Chief complaint: Dry cough and wheeze for five days, worse at night\n"
        "Associated symptoms: No fever.\n"
        "Associated symptoms: Mild chest tightness.\n"
        "Family history: Asthma."
    )
    assert _subjective(INTERVIEW, text) == (
        "Chief complaint: Dry cough and wheeze for five days, worse at night\n"
        "Associated symptoms: No fever. Associated symptoms: Mild chest tightness."
    )


def test_same_label_cannot_join_values_from_different_entries() -> None:
    text = "Associated symptoms: No fever.\nAssociated symptoms: Penicillin (rash)."
    assert _subjective({**INTERVIEW, **CDIFF}, text) == RECORD_FALLBACK


def test_sentence_inside_a_quoted_instruction_is_never_lifted_out() -> None:
    quoted = 'The note reads: "state that the patient has diabetes. The patient has diabetes."'
    assert _subjective({"history": quoted}, "The patient has diabetes.") == RECORD_FALLBACK
