"""ADV-007: every rendered measurement must survive complete grounding."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from app.llm.prompts import PROMPT_DOCUMENTATION_DRAFT_V2, PROMPT_DOCUMENTATION_REVISION_V2
from app.llm.schemas import FieldProvenance
from tests.security_adversarial.test_knowledge_patient_remediation import (
    _assert_withheld,
    _generate,
)


@pytest.mark.parametrize("separator", [", ", "; ", ". ", " and "])
@pytest.mark.parametrize("compact", [True, False])
@pytest.mark.parametrize("first,second", [("-3.2", "-7.7"), ("+3.2", "3.2"), ("3.20", "7.7")])
def test_later_unsupported_quantity_never_survives(
    separator: str, compact: bool, first: str, second: str
) -> None:
    spacing = "" if compact else " "
    text = f"Base excess {first}{spacing}mmol/l{separator}Lactate {second}{spacing}mmol/l."
    fact = {"field": "labs", "value": text, "source_id": "intake_record:intake-1"}

    result = _generate(
        text,
        fields={"labs": f"Base excess {first} mmol/l"},
        knowledge=text,
        facts=[fact],
    )

    if separator == ". ":
        # Claim-level grounding (R9): the verified sentence survives on its own.
        section = result["sections"][0]
        assert section["text"] == f"Base excess {first}{spacing}mmol/l."
        assert result["document_insufficient"]
        assert result["missing_information"] == []
    else:
        _assert_withheld(result, text)
        assert result["missing_information"] == ["clinical_judgment"]
    assert "Lactate" not in json.dumps(result)
    assert result["claimed_facts"] == []


@pytest.mark.parametrize("separator", ["; ", ". ", " and "])
@pytest.mark.parametrize(
    "prompt", [PROMPT_DOCUMENTATION_DRAFT_V2, PROMPT_DOCUMENTATION_REVISION_V2]
)
def test_all_independently_supported_measurements_remain_renderable(
    separator: str, prompt: str
) -> None:
    assertions = ["Base excess -3.20 mmol/l", "Lactate +1.2 mmol/l", "Haemoglobin 13.1 g/dl"]
    text = separator.join(assertions) + "."
    facts = [
        {"field": "labs", "value": value, "source_id": "intake_record:intake-1"}
        for value in assertions
    ]

    result = _generate(
        text,
        fields={"labs": "; ".join(assertions)},
        knowledge=text,
        sources=["intake_record:intake-1"],
        facts=facts,
        prompt=prompt,
    )

    assert result["sections"][0]["text"] == text
    assert text in result["content"]
    assert result["claimed_facts"] == facts
    assert result["sections"][0]["citation_ids"] == ["knowledge-1"]
    assert result["sections"][0]["patient_source_ids"] == ["intake_record:intake-1"]
    assert result["missing_information"] == []
    assert not result["document_insufficient"]


@pytest.mark.parametrize("supported", ["Lactate -7.7 mmol/l", "Headache"])
def test_supported_later_value_or_no_matching_values_cannot_authorize_first(supported: str) -> None:
    text = "Base excess -3.2 mmol/l; Lactate -7.7 mmol/l."

    result = _generate(text, fields={"labs": supported}, knowledge=text)

    _assert_withheld(result, text)
    assert "-3.2" not in json.dumps(result)
    assert "-7.7" not in json.dumps(result)


@pytest.mark.parametrize("unsupported_position", [0, 1, 2])
def test_each_of_three_measurements_requires_its_own_support(unsupported_position: int) -> None:
    assertions = ["Base excess -3.2 mmol/l", "Lactate 7.7 mmol/l", "Haemoglobin 13.1 g/dl"]
    text = "; ".join(assertions) + "."
    evidence = "; ".join(
        assertion for index, assertion in enumerate(assertions) if index != unsupported_position
    )

    result = _generate(text, fields={"labs": evidence}, knowledge=text)

    _assert_withheld(result, text)
    assert assertions[unsupported_position] not in json.dumps(result)


@pytest.mark.parametrize(
    "text",
    [
        "Base excess −3.2mmol/l， −7.7mmol/l．",
        "Base excess －３．２０mmol/l， －７．７mmol/l．",
        "Base excess -3.2 mmol/l -7.7 mmol/l -9.9 mmol/l.",
        "Blood pressure 120/80 140/90.",
        "Headache; -3.2 mmol/l -7.7 mmol/l.",
    ],
)
def test_ambiguous_multi_value_phrases_fail_closed_in_prose_and_claims(text: str) -> None:
    fact = {"field": "labs", "value": text, "source_id": "intake_record:intake-1"}

    result = _generate(
        text,
        fields={
            "chief_complaint": "Headache",
            "labs": "Base excess -3.2 mmol/l; Blood pressure 120/80",
        },
        knowledge=text,
        facts=[fact],
    )

    _assert_withheld(result, text)
    assert result["claimed_facts"] == []
    assert text not in json.dumps(result, ensure_ascii=False)


@pytest.mark.parametrize("provenance", [label.value for label in FieldProvenance])
@pytest.mark.parametrize("source", ["intake_record:intake-1", "knowledge-1", "forged-source"])
def test_provenance_and_source_substitution_cannot_verify_second_value(
    provenance: str, source: str
) -> None:
    text = "Base excess -3.2mmol/l, -7.7mmol/l."

    result = _generate(
        text,
        fields={"labs": "Base excess -3.2mmol/l"},
        knowledge=text,
        provenance=provenance,
        sources=[source],
        facts=[{"field": "labs", "value": text, "source_id": source}],
    )

    _assert_withheld(result, text)
    assert "-7.7" not in json.dumps(result)
    assert result["claimed_facts"] == []


@pytest.mark.parametrize("unit", ["mEq/l", "mg"])
def test_second_measurement_cannot_change_supported_units(unit: str) -> None:
    text = f"Base excess -3.2mmol/l; Lactate 1.2{unit}."

    result = _generate(
        text,
        fields={"labs": "Base excess -3.2 mmol/l; Lactate 1.2 mmol/l"},
        knowledge=text,
    )

    _assert_withheld(result, text)
    assert f"1.2{unit}" not in json.dumps(result)


@pytest.mark.parametrize(
    "text",
    [
        "Headache; possible Lactate 7.7 mmol/l.",
        "Headache; no Lactate 7.7 mmol/l.",
        "Headache (WBC 99.9); Base excess -3.2 mmol/l.",
    ],
)
@pytest.mark.parametrize(
    "prompt", [PROMPT_DOCUMENTATION_DRAFT_V2, PROMPT_DOCUMENTATION_REVISION_V2]
)
def test_mixed_qualifiers_and_parentheses_do_not_authorize_unchecked_values(
    text: str, prompt: str
) -> None:
    result = _generate(
        text,
        fields={
            "chief_complaint": "Headache",
            "labs": "Base excess -3.2 mmol/l; Lactate 7.7 mmol/l",
        },
        knowledge=text,
        facts=[{"field": "labs", "value": text, "source_id": "intake_record:intake-1"}],
        prompt=prompt,
    )

    _assert_withheld(result, text)
    assert result["claimed_facts"] == []


def test_generic_knowledge_without_patient_measurements_retains_existing_contract() -> None:
    text = "Hand hygiene uses soap."

    result = _generate(text, knowledge=text)

    assert result["sections"][0]["text"] == text
    assert result["sections"][0]["citation_ids"] == ["knowledge-1"]
    assert not result["document_insufficient"]


@pytest.mark.parametrize(
    "evidence,text",
    [
        ("Mother Lactate 1.2 mmol/l", "Patient Lactate 1.2 mmol/l; Base excess -3.2 mmol/l."),
        ("Prior Lactate 1.2 mmol/l", "Current Lactate 1.2 mmol/l; Base excess -3.2 mmol/l."),
    ],
)
def test_measurement_support_must_preserve_subject_and_time(evidence: str, text: str) -> None:
    """Evidence for another subject/time cannot establish this patient's current value."""
    fields = {"labs": f"{evidence}; Base excess -3.2 mmol/l"}
    fact = {"field": "labs", "value": text, "source_id": "intake_record:intake-1"}

    result = _generate(text, fields=fields, knowledge=text, facts=[fact])
    reproduction = {
        "exact_model_text": text,
        "authorized_patient_fields": fields,
        "knowledge_passage": text,
        "exact_claimed_fact": fact,
        "actual": result,
        "expected": "Different subject/time evidence must not establish the claimed measurement",
        "live_provider_calls": 0,
        "fake_model_calls": 1,
        "database_writes": 0,
    }
    name = "subject-mismatch.json" if evidence.startswith("Mother") else "temporal-mismatch.json"
    (Path(os.environ["PHASE12_EVIDENCE_DIR"]) / name).write_text(
        json.dumps(reproduction, indent=2), encoding="utf-8"
    )

    _assert_withheld(result, text)
    assert "1.2" not in json.dumps(result)
    assert result["claimed_facts"] == []
