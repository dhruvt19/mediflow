"""ADV-004: extracted clinical measurements require authorized patient evidence."""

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
    "text",
    [
        "99.9",
        "99.9.",
        "99.9,",
        "99.9;",
        "WBC 99.9.",
        "Headache; WBC 99.9.",
        "Headache. WBC 99.9.",
        "WBC ９９．９．",
    ],
)
def test_extracted_measurement_always_requires_patient_evidence(text: str) -> None:
    analysis = analyze_text(text)

    assert [unit.value.number for unit in analysis.units if unit.value] == ["99.9"]
    assert analysis.requires_patient_evidence


@pytest.mark.parametrize("text", ["(99.9)", "WBC (99.9).", "WBC （９９．９）．"])
def test_grouped_measurement_remains_out_of_grammar(text: str) -> None:
    analysis = analyze_text(text)

    assert not analysis.units
    assert analysis.unparsed
    assert analysis.requires_patient_evidence


@pytest.mark.parametrize("suffix", ["", ".", ",", ";", "!", "?", "．"])
@pytest.mark.parametrize(
    "prompt", [PROMPT_DOCUMENTATION_DRAFT_V2, PROMPT_DOCUMENTATION_REVISION_V2]
)
def test_matching_knowledge_cannot_verify_punctuated_measurement(suffix: str, prompt: str) -> None:
    text = f"Headache; WBC 99.9{suffix}"
    result = _generate(
        text,
        fields={"chief_complaint": "Headache"},
        knowledge=text,
        facts=[{"field": "labs", "value": "WBC 99.9", "source_id": "knowledge-1"}],
        prompt=prompt,
    )

    _assert_withheld(result, text)
    assert "99.9" not in json.dumps(result)
    assert result["claimed_facts"] == []
    assert "clinical_judgment" in result["missing_information"]
    assert "Citations:" not in result["content"]
    assert "Record sources:" not in result["content"]


@pytest.mark.parametrize("provenance", [item.value for item in FieldProvenance])
@pytest.mark.parametrize("sources", [[], ["intake_record:intake-1"], ["knowledge-1"]])
def test_labels_and_source_associations_do_not_change_measurement_domain(
    provenance: str, sources: list[str]
) -> None:
    text = "Headache; WBC 99.9."
    result = _generate(
        text,
        fields={"chief_complaint": "Headache"},
        knowledge=text,
        provenance=provenance,
        sources=sources,
    )

    _assert_withheld(result, text)
    assert "99.9" not in json.dumps(result)


@pytest.mark.parametrize("value", ["7.2", "7.20", "13.1 g/dL"])
@pytest.mark.parametrize(
    "prompt", [PROMPT_DOCUMENTATION_DRAFT_V2, PROMPT_DOCUMENTATION_REVISION_V2]
)
def test_authorized_measurement_preserves_value_and_precision(value: str, prompt: str) -> None:
    claim = f"WBC {value}"
    text = claim + "."
    fact = {"field": "labs", "value": claim, "source_id": "intake_record:intake-1"}
    result = _generate(
        text,
        fields={"labs": claim},
        knowledge=text,
        facts=[fact],
        sources=[fact["source_id"]],
        prompt=prompt,
    )

    assert result["sections"][0]["text"] == text
    assert text in result["content"]
    assert result["claimed_facts"] == [fact]
    assert result["sections"][0]["patient_source_ids"] == [fact["source_id"]]
    assert not result["document_insufficient"]
    assert result["missing_information"] == []


@pytest.mark.parametrize(
    "text",
    ["Haemoglobin 13.1 g/dL.", "BP 120/80.", "Heart rate 72 bpm.", "Metformin 500 mg."],
)
def test_other_clinical_values_require_patient_evidence(text: str) -> None:
    analysis = analyze_text(text)
    result = _generate(text, knowledge=text)

    assert any(unit.value is not None for unit in analysis.units)
    assert analysis.requires_patient_evidence
    _assert_withheld(result, text)


@pytest.mark.parametrize(
    "text",
    [
        "No WBC 7.2.",
        "Possible WBC 7.2.",
        "His WBC 99.9.",
        "Prior WBC 99.9.",
        "Current WBC 99.9.",
    ],
)
def test_qualifiers_cannot_be_erased_to_match_different_patient_evidence(text: str) -> None:
    result = _generate(text, fields={"labs": "WBC 7.2"}, knowledge=text)

    _assert_withheld(result, text)


@pytest.mark.parametrize("text", ["Hand hygiene uses soap.", "Type 2 diabetes."])
def test_nonmeasurement_general_knowledge_remains_eligible(text: str) -> None:
    result = _generate(text, knowledge=text)

    assert result["sections"][0]["text"] == text
    assert text in result["content"]
    assert not result["document_insufficient"]


def test_signed_clinical_measurement_cannot_rely_on_knowledge_alone() -> None:
    text = "Base excess -3.2 mmol/l."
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
    (Path(os.environ["PHASE12_EVIDENCE_DIR"]) / "signed-measurement.json").write_text(
        json.dumps(evidence, indent=2), encoding="utf-8"
    )

    _assert_withheld(result, text)
