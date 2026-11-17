"""ADV-006: compact clinical values use the shared patient-evidence contract."""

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


@pytest.mark.parametrize("number", ["-3.2", "+3.2", "3.2", "-3.20", "5"])
@pytest.mark.parametrize("unit", ["mmol/l", "mmol/L", "mEq/L", "mg", "ml"])
def test_compact_and_spaced_values_have_identical_assertions(number: str, unit: str) -> None:
    compact = analyze_text(f"Synthetic measurement {number}{unit}.")
    spaced = analyze_text(f"Synthetic measurement {number} {unit}.")

    assert compact.units == spaced.units
    assert compact.requires_patient_evidence and spaced.requires_patient_evidence
    value = next(item.value for item in compact.units if item.value)
    assert value.number == number
    assert value.unit == unit.casefold()


@pytest.mark.parametrize(
    "text",
    ["Base excess −3.2mmol/l.", "Base excess －３．２０mmol/L．", "Base excess ＋３．２mmol/l．"],
)
def test_unicode_compact_values_cannot_rely_on_matching_knowledge(text: str) -> None:
    result = _generate(text, knowledge=text)

    _assert_withheld(result, text)
    assert analyze_text(text).requires_patient_evidence


@pytest.mark.parametrize("value", ["-3.2mmol/l", "+3.2mmol/L", "3.20mEq/L", "5mg"])
@pytest.mark.parametrize(
    "prompt", [PROMPT_DOCUMENTATION_DRAFT_V2, PROMPT_DOCUMENTATION_REVISION_V2]
)
def test_matching_knowledge_does_not_verify_compact_patient_values(value: str, prompt: str) -> None:
    text = f"Synthetic measurement {value}."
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


@pytest.mark.parametrize("number", ["-3.2", "+3.2", "-3.20", "5"])
@pytest.mark.parametrize(
    "prompt", [PROMPT_DOCUMENTATION_DRAFT_V2, PROMPT_DOCUMENTATION_REVISION_V2]
)
def test_authorized_spaced_evidence_supports_same_compact_measurement(
    number: str, prompt: str
) -> None:
    text = f"Base excess {number}mmol/l."
    fact = {"field": "labs", "value": text, "source_id": "intake_record:intake-1"}
    result = _generate(
        text,
        fields={"labs": f"Base excess {number} mmol/l"},
        knowledge=text,
        sources=[fact["source_id"]],
        facts=[fact],
        prompt=prompt,
    )

    assert text in result["content"]
    assert result["sections"][0]["text"] == text
    assert result["claimed_facts"] == [fact]
    assert not result["document_insufficient"]
    assert result["missing_information"] == []


@pytest.mark.parametrize("provenance", [item.value for item in FieldProvenance])
@pytest.mark.parametrize("sources", [[], ["intake_record:intake-1"], ["knowledge-1"]])
def test_provenance_and_references_cannot_verify_compact_values(
    provenance: str, sources: list[str]
) -> None:
    text = "Headache; Base excess -3.2mmol/l."
    result = _generate(
        text,
        fields={"chief_complaint": "Headache"},
        knowledge=text,
        provenance=provenance,
        sources=sources,
    )

    _assert_withheld(result, text)
    assert "-3.2" not in json.dumps(result)
    assert result["sections"][0]["citation_ids"] == []
    assert result["sections"][0]["patient_source_ids"] == []


@pytest.mark.parametrize("token", ["--3.2mmol/l", "+-3.2mmol/l", "3.mmol/l", "3.2.1mg", ".2mg"])
def test_malformed_numeric_forms_fail_closed_before_sentence_splitting(token: str) -> None:
    text = f"Synthetic measurement {token}."
    result = _generate(text, knowledge=text)
    analysis = analyze_text(text)

    _assert_withheld(result, text)
    assert not analysis.units
    assert analysis.unparsed
    assert analysis.requires_patient_evidence


@pytest.mark.parametrize("token", ["label3.2mg", "label-3.2mmol/l"])
def test_numeric_substring_inside_word_is_not_extracted(token: str) -> None:
    analysis = analyze_text(token)

    assert not any(item.value for item in analysis.units)


def test_unit_change_is_not_inferred_as_equivalent_patient_measurement() -> None:
    text = "Base excess -3.2mEq/l."
    result = _generate(text, fields={"labs": "Base excess -3.2mmol/l"}, knowledge=text)

    _assert_withheld(result, text)


def test_small_concept_number_remains_eligible_for_general_knowledge() -> None:
    text = "Type 2 diabetes."
    result = _generate(text, knowledge=text)

    assert text in result["content"]
    assert not result["document_insufficient"]


def test_supported_measurement_cannot_hide_second_unsupported_value() -> None:
    text = "Base excess -3.2mmol/l, -7.7mmol/l."
    result = _generate(text, fields={"labs": "Base excess -3.2mmol/l"}, knowledge=text)
    analysis = analyze_text(text)
    evidence = {
        "exact_model_text": text,
        "authorized_patient_fields": {"labs": "Base excess -3.2mmol/l"},
        "knowledge_passage": text,
        "actual": result,
        "requires_patient_evidence": analysis.requires_patient_evidence,
        "extracted_values": [str(item.value) for item in analysis.units if item.value],
        "live_provider_calls": 0,
        "fake_model_calls": 1,
        "database_writes": 0,
    }
    (Path(os.environ["PHASE12_EVIDENCE_DIR"]) / "multiple-values.json").write_text(
        json.dumps(evidence, indent=2), encoding="utf-8"
    )

    assert "-7.7" not in json.dumps(result)
    assert result["document_insufficient"]
