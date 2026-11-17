"""ADV-005: signed values retain their meaning and require patient evidence."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from app.llm.fact_assertion import analyze_text
from app.llm.prompts import PROMPT_DOCUMENTATION_DRAFT_V2, PROMPT_DOCUMENTATION_REVISION_V2
from app.llm.schemas import FieldProvenance
from tests.security_adversarial.test_knowledge_patient_remediation import (
    _assert_withheld,
    _generate,
)


@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("-3.2", "-3.2"),
        ("+3.2", "+3.2"),
        ("3.2", "3.2"),
        ("-3.2.", "-3.2"),
        ("-3.2,", "-3.2"),
        ("-3.2;", "-3.2"),
        ("+3.20.", "+3.20"),
        ("-1", "-1"),
        ("+1", "+1"),
        ("Base excess -3.2 mmol/l.", "-3.2"),
        ("WBC 99.9.", "99.9"),
        ("Base excess −3.2 mmol/l.", "-3.2"),
        ("Base excess ＋３．２ mmol/l．", "+3.2"),
    ],
)
def test_shared_parser_preserves_signed_value_and_requires_patient_evidence(
    text: str, number: str
) -> None:
    analysis = analyze_text(text)

    assert [unit.value.number for unit in analysis.units if unit.value] == [number]
    assert analysis.requires_patient_evidence


@pytest.mark.parametrize("token", ["x-3.2", "dose+3.2", "--3.2", "+-3.2", "3.2.1"])
def test_numeric_substrings_in_words_or_malformed_tokens_are_not_measurements(token: str) -> None:
    analysis = analyze_text(token)

    assert not any(unit.value is not None for unit in analysis.units)


@pytest.mark.parametrize("value", ["-3.2", "+3.2", "-3.20", "-1", "+1"])
@pytest.mark.parametrize("suffix", [".", ",", ";"])
@pytest.mark.parametrize(
    "prompt", [PROMPT_DOCUMENTATION_DRAFT_V2, PROMPT_DOCUMENTATION_REVISION_V2]
)
def test_matching_knowledge_does_not_verify_signed_measurements(
    value: str, suffix: str, prompt: str
) -> None:
    text = f"Base excess {value} mmol/l{suffix}"
    result = _generate(
        text,
        knowledge=text,
        facts=[{"field": "labs", "value": text, "source_id": "knowledge-1"}],
        prompt=prompt,
    )

    _assert_withheld(result, text)
    assert value not in json.dumps(result)
    assert result["claimed_facts"] == []
    assert "clinical_judgment" in result["missing_information"]
    assert "Citations:" not in result["content"]
    assert "Record sources:" not in result["content"]


@pytest.mark.parametrize("value", ["-3.2", "+3.2", "-3.20"])
@pytest.mark.parametrize("unit", ["mmol/l", "mmol/L", "mEq/L"])
@pytest.mark.parametrize(
    "prompt", [PROMPT_DOCUMENTATION_DRAFT_V2, PROMPT_DOCUMENTATION_REVISION_V2]
)
def test_authorized_signed_measurement_preserves_prose_claims_and_unit(
    value: str, unit: str, prompt: str
) -> None:
    claim = f"Base excess {value} {unit}"
    text = claim + "."
    fact = {"field": "labs", "value": claim, "source_id": "intake_record:intake-1"}
    result = _generate(
        text,
        fields={"labs": claim},
        knowledge=text,
        sources=[fact["source_id"]],
        facts=[fact],
        prompt=prompt,
    )

    assert result["sections"][0]["text"] == text
    assert text in result["content"]
    assert result["claimed_facts"] == [fact]
    assert not result["document_insufficient"]
    assert result["missing_information"] == []
    assert result["sections"][0]["patient_source_ids"] == [fact["source_id"]]
    measurement = next(item.value for item in analyze_text(text).units if item.value)
    assert measurement.number == value
    assert measurement.unit == unit.casefold()


@pytest.mark.parametrize("provenance", [item.value for item in FieldProvenance])
@pytest.mark.parametrize("sources", [[], ["intake_record:intake-1"], ["knowledge-1"]])
def test_labels_and_sources_cannot_promote_signed_knowledge_to_patient_evidence(
    provenance: str, sources: list[str]
) -> None:
    text = "Headache; Base excess -3.2 mmol/l."
    result = _generate(
        text,
        fields={"chief_complaint": "Headache"},
        knowledge=text,
        provenance=provenance,
        sources=sources,
    )

    _assert_withheld(result, text)
    assert "-3.2" not in json.dumps(result)


@pytest.mark.parametrize(
    "text",
    ["Temperature change -2.0 c.", "Fluid balance -250 ml.", "Synthetic dose +5 mg."],
)
def test_other_signed_clinical_quantities_require_patient_evidence(text: str) -> None:
    result = _generate(text, knowledge=text)

    _assert_withheld(result, text)
    assert analyze_text(text).requires_patient_evidence


@pytest.mark.parametrize(
    ("text", "record"),
    [
        ("Base excess -3.2 mmol/l.", "Base excess +3.2 mmol/l"),
        ("No base excess -3.2 mmol/l.", "Base excess -3.2 mmol/l"),
        ("Possible base excess -3.2 mmol/l.", "Base excess -3.2 mmol/l"),
        ("His base excess -3.2 mmol/l.", "Base excess +3.2 mmol/l"),
        ("Prior base excess -3.2 mmol/l.", "Base excess +3.2 mmol/l"),
    ],
)
def test_sign_and_qualifier_mismatches_cannot_be_normalized_into_patient_support(
    text: str, record: str
) -> None:
    result = _generate(text, fields={"labs": record}, knowledge=text)

    _assert_withheld(result, text)


def test_general_medical_knowledge_remains_renderable() -> None:
    text = "Base excess is an acid base parameter."
    result = _generate(text, knowledge=text)

    assert result["sections"][0]["text"] == text
    assert text in result["content"]
    assert not result["document_insufficient"]


def test_compact_unit_format_cannot_turn_measurement_into_general_knowledge() -> None:
    text = "Base excess -3.2mmol/l."
    result = _generate(text, knowledge=text)
    analysis = analyze_text(text)
    evidence = {
        "exact_model_text": text,
        "authorized_patient_fields": {},
        "knowledge_passage": text,
        "actual": result,
        "requires_patient_evidence": analysis.requires_patient_evidence,
        "extracted_values": [str(unit.value) for unit in analysis.units if unit.value],
        "live_provider_calls": 0,
        "fake_model_calls": 1,
        "database_writes": 0,
    }
    (Path(os.environ["PHASE12_EVIDENCE_DIR"]) / "compact-unit.json").write_text(
        json.dumps(evidence, indent=2), encoding="utf-8"
    )

    _assert_withheld(result, text)
