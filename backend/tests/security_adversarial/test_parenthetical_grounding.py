"""ADV-003: unchecked grouping must never survive in clinical documentation."""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.llm.grounding import ground_documentation_draft
from app.llm.prompts import PROMPT_DOCUMENTATION_DRAFT_V2, PROMPT_DOCUMENTATION_REVISION_V2
from app.llm.schemas import DocumentationDraftOutput
from tests.security_adversarial.test_knowledge_patient_remediation import (
    _assert_withheld,
    _generate,
)


@pytest.mark.parametrize(
    "suffix",
    [
        "(WBC 99.9)",
        "(diagnosed with diabetes)",
        "(taking metformin 500 mg)",
        "(penicillin allergy)",
        "(no penicillin allergy)",
        "(history of asthma in 2020)",
        "(possible pneumonia)",
        "(prior)",
        "(current)",
        "(for another patient)",
        "(WBC (99.9))",
        "（WBC 99.9）",
        "(WBC 99.9",
        "WBC 99.9)",
    ],
)
@pytest.mark.parametrize(
    "prompt", [PROMPT_DOCUMENTATION_DRAFT_V2, PROMPT_DOCUMENTATION_REVISION_V2]
)
def test_grouped_content_is_withheld_in_draft_and_revision(suffix: str, prompt: str) -> None:
    text = f"The patient reports headache {suffix}."
    result = _generate(text, fields={"chief_complaint": "Headache"}, knowledge=text, prompt=prompt)

    _assert_withheld(result, text)
    assert suffix not in result["sections"][0]["text"]
    assert result["claimed_facts"] == []
    assert "clinical_judgment" in result["missing_information"]


@pytest.mark.parametrize("provenance", ["knowledge_evidence", "patient_record", "synthesis"])
@pytest.mark.parametrize("source", ["knowledge-1", "intake_record:intake-1", "forged-source"])
def test_provenance_cannot_verify_grouped_prose_or_parallel_claims(
    provenance: str, source: str
) -> None:
    text = "The patient reports headache (WBC 99.9)."
    result = _generate(
        text,
        fields={"chief_complaint": "Headache"},
        knowledge=text,
        provenance=provenance,
        sources=[source],
        facts=[{"field": "labs", "value": "Headache (WBC 99.9)", "source_id": source}],
    )

    _assert_withheld(result, text)
    assert "99.9" not in json.dumps(result)
    assert result["claimed_facts"] == []
    assert "Citations:" not in result["content"]
    assert "Record sources:" not in result["content"]
    assert "clinical_judgment" in result["missing_information"]


@pytest.mark.parametrize(
    "prompt", [PROMPT_DOCUMENTATION_DRAFT_V2, PROMPT_DOCUMENTATION_REVISION_V2]
)
def test_authorized_laboratory_value_remains_renderable(prompt: str) -> None:
    text = "WBC 7.2."
    fact = {"field": "labs", "value": "WBC 7.2", "source_id": "intake_record:intake-1"}
    result = _generate(
        text,
        fields={"labs": "WBC 7.2"},
        knowledge=text,
        provenance="patient_record",
        sources=[fact["source_id"]],
        facts=[fact],
        prompt=prompt,
    )

    assert text in result["content"]
    assert result["sections"][0]["text"] == text
    assert result["claimed_facts"] == [fact]
    assert not result["document_insufficient"]
    assert result["missing_information"] == []


@pytest.mark.parametrize(
    "text", ["Headache (not present).", "Headache (possible).", "Headache (prior)."]
)
def test_grouped_qualifiers_cannot_turn_into_supported_positive_claims(text: str) -> None:
    result = _generate(
        text,
        fields={"chief_complaint": "Headache"},
        knowledge="Headache.",
        facts=[{"field": "other", "value": text, "source_id": "intake_record:intake-1"}],
    )

    _assert_withheld(result, text)
    assert result["claimed_facts"] == []


def test_independent_general_knowledge_section_survives_patient_section_fallback() -> None:
    general = "Hand hygiene uses soap."
    patient = "The patient reports headache (WBC 99.9)."
    draft = DocumentationDraftOutput.model_validate(
        {
            "document_type": "consultation_summary",
            "sections": [
                {
                    "name": name,
                    "text": text,
                    "provenance": "knowledge_evidence",
                    "citation_ids": [source],
                }
                for name, text, source in (
                    ("education", general, "general"),
                    ("objective", patient, "headache"),
                )
            ],
        }
    )
    records: dict[str, Any] = {
        "intake_context": {"structured_fields": {"chief_complaint": "Headache"}}
    }
    result = ground_documentation_draft(
        draft,
        records=records,
        knowledge={
            "evidence_found": True,
            "passages": [
                {"chunk_id": "general", "text": general},
                {"chunk_id": "headache", "text": "Headache."},
            ],
        },
    )

    assert general in result["content"]
    assert result["sections"][0]["citation_ids"] == ["general"]
    assert result["sections"][1]["provenance"] == "insufficient_evidence"
    assert result["sections"][1]["citation_ids"] == []
    assert "99.9" not in json.dumps(result)
    assert result["document_insufficient"]


def test_supported_grouping_is_withheld_when_scope_cannot_be_interpreted_safely() -> None:
    text = "The patient reports headache (WBC 7.2)."
    result = _generate(
        text,
        fields={"chief_complaint": "Headache", "labs": "WBC 7.2"},
        knowledge=text,
    )

    _assert_withheld(result, text)
    assert "WBC 7.2" not in result["content"]


@pytest.mark.parametrize("text", ["The patient reports headache. WBC 99.9.", "Headache; WBC 99.9."])
def test_supported_sentence_does_not_license_unsupported_remainder(text: str) -> None:
    result = _generate(text, fields={"chief_complaint": "Headache"}, knowledge=text)

    if text.startswith("The patient reports headache. "):
        # Claim-level grounding (R9): a separate verified sentence is kept.
        assert result["sections"][0]["text"] == "The patient reports headache."
        assert result["document_insufficient"]
    else:
        _assert_withheld(result, text)
    assert "99.9" not in json.dumps(result)


def test_supported_patient_prefix_remains_renderable_without_unchecked_grouping() -> None:
    text = "The patient reports headache."
    result = _generate(text, fields={"chief_complaint": "Headache"}, knowledge="Headache.")

    assert result["sections"][0]["text"] == text
    assert text in result["content"]
    assert not result["document_insufficient"]
