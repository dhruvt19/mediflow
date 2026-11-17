"""ADV-002: knowledge citations must not establish an individual's facts."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

from app.llm.fake import FakeLlmClient
from app.llm.prompts import PROMPT_DOCUMENTATION_DRAFT_V2, PROMPT_DOCUMENTATION_REVISION_V2
from app.llm.schemas import FieldProvenance
from app.orchestration.state import WorkflowState
from app.services.documentation_agent import DocumentationAgent


def _generate(
    text: str,
    *,
    fields: dict[str, str] | None = None,
    knowledge: str = "Penicillin allergy.",
    provenance: str = "knowledge_evidence",
    sources: list[str] | None = None,
    prompt: str = PROMPT_DOCUMENTATION_DRAFT_V2,
    facts: list[dict[str, str]] | None = None,
    section_name: str = "objective",
) -> dict[str, Any]:
    state = WorkflowState(
        records_context={
            "intake_context": {"id": "intake-1", "structured_fields": fields or {}},
            "source_metadata": [{"source_type": "intake_record", "source_id": "intake-1"}],
        },
        knowledge_context={
            "evidence_found": bool(knowledge),
            "passages": [{"chunk_id": "knowledge-1", "text": knowledge}],
        },
    )
    if prompt == PROMPT_DOCUMENTATION_REVISION_V2:
        state["reviewer_feedback"] = "Retain the assertion and citation."
    payload = {
        "document_type": "consultation_summary",
        "sections": [
            {
                "name": section_name,
                "text": text,
                "provenance": provenance,
                "citation_ids": ["knowledge-1"],
                "patient_source_ids": sources or [],
            }
        ],
        "claimed_facts": facts or [],
    }
    model = FakeLlmClient(responses={prompt: json.dumps(payload)})
    result = DocumentationAgent(model).generate(state)
    assert len(model.calls) == 1
    return result


def _assert_withheld(result: dict[str, Any], text: str) -> None:
    assert text not in result["content"]
    section = result["sections"][0]
    assert section["provenance"] == "insufficient_evidence"
    assert section["citation_ids"] == []
    assert section["patient_source_ids"] == []
    assert result["document_insufficient"]


@pytest.mark.parametrize("provenance", [label.value for label in FieldProvenance])
@pytest.mark.parametrize("sources", [[], ["intake_record:intake-1"], ["unrelated-source"]])
@pytest.mark.parametrize(
    "prompt", [PROMPT_DOCUMENTATION_DRAFT_V2, PROMPT_DOCUMENTATION_REVISION_V2]
)
def test_labels_and_sources_cannot_promote_general_knowledge_to_patient_evidence(
    provenance: str, sources: list[str], prompt: str
) -> None:
    text = "The patient has penicillin allergy."
    result = _generate(
        text, fields={"allergies": "none"}, provenance=provenance, sources=sources, prompt=prompt
    )
    _assert_withheld(result, text)


@pytest.mark.parametrize("provenance", ["knowledge_evidence", "patient_record", "synthesis"])
def test_explicit_patient_evidence_preserves_supported_patient_assertion(provenance: str) -> None:
    text = "The patient has penicillin allergy."
    result = _generate(
        text,
        fields={"allergies": "penicillin allergy"},
        provenance=provenance,
        sources=["intake_record:intake-1"],
    )
    assert text in result["content"]
    assert result["sections"][0]["text"] == text
    assert result["sections"][0]["patient_source_ids"] == ["intake_record:intake-1"]


@pytest.mark.parametrize(
    "text", ["Penicillin allergy.", "Penicillin allergy is common.", "Hand hygiene uses soap."]
)
def test_supported_general_knowledge_remains_renderable(text: str) -> None:
    result = _generate(text, knowledge=text)
    assert text in result["content"]
    assert result["sections"][0]["provenance"] == "knowledge_evidence"
    assert result["sections"][0]["citation_ids"] == ["knowledge-1"]


@pytest.mark.parametrize(
    "text",
    [
        "Penicillin allergy. The patient has penicillin allergy.",
        "The patient has penicillin allergy and asthma.",
        "His penicillin allergy.",
        "She has penicillin allergy.",
        "Patient: penicillin allergy.",
        "The patient's penicillin allergy.",
        "Penicillin allergy (for this patient).",
        "Prior penicillin allergy.",
        "Current penicillin allergy.",
        "The patient has no penicillin allergy.",
        "The patient takes metformin.",
        "The patient had appendectomy.",
        "The patient has diabetes.",
        "Haemoglobin 99.9 g/dL.",
        "If penicillin allergy, review.",
    ],
)
def test_patient_and_indeterminate_content_cannot_rely_on_matching_knowledge(text: str) -> None:
    result = _generate(text, knowledge=text)
    _assert_withheld(result, text)


@pytest.mark.parametrize(
    "fields", [{}, {"chief_complaint": "Headache"}, {"allergies": "No penicillin allergy."}]
)
def test_missing_irrelevant_or_contradictory_patient_records_fail_closed(
    fields: dict[str, str],
) -> None:
    text = "The patient has penicillin allergy."
    _assert_withheld(_generate(text, fields=fields), text)


@pytest.mark.parametrize("knowledge", ["", "Penicillin allergy counseling."])
def test_empty_or_related_knowledge_is_not_patient_support(knowledge: str) -> None:
    text = "The patient has penicillin allergy."
    _assert_withheld(_generate(text, knowledge=knowledge), text)


@pytest.mark.parametrize("source", ["knowledge-1", "chunk:knowledge-1", "intake_record:intake-1"])
def test_rendered_prose_sources_and_claim_lists_remove_unsupported_patient_fact(
    source: str,
) -> None:
    text = "The patient has penicillin allergy."
    result = _generate(
        text,
        fields={"allergies": "none"},
        sources=[source],
        facts=[{"field": "allergies", "value": "penicillin allergy", "source_id": source}],
    )
    _assert_withheld(result, text)
    assert result["claimed_facts"] == []
    assert "Record sources:" not in result["content"]


@pytest.mark.parametrize("section_name", ["subjective", "objective", "body", "medical_history"])
def test_section_name_cannot_change_evidence_domain(section_name: str) -> None:
    text = "The patient has penicillin allergy."
    _assert_withheld(_generate(text, section_name=section_name), text)


def test_supported_prefix_cannot_hide_unsupported_parenthetical_patient_value() -> None:
    text = "The patient reports headache (WBC 99.9)."
    result = _generate(text, fields={"chief_complaint": "Headache"}, knowledge="Headache.")
    evidence = {
        "authorized_patient_fields": {"chief_complaint": "Headache"},
        "knowledge_passage": {"chunk_id": "knowledge-1", "text": "Headache."},
        "exact_model_section": {
            "name": "objective",
            "text": text,
            "provenance": "knowledge_evidence",
            "citation_ids": ["knowledge-1"],
            "patient_source_ids": [],
        },
        "claimed_facts": [],
        "actual_grounded_result": result,
        "expected": "Unsupported WBC 99.9 is withheld from final rendered documentation",
        "unsupported_value_survived": "WBC 99.9" in result["content"],
        "live_provider_calls": 0,
        "fake_llm_calls": 1,
        "database_or_checkpoint_writes": 0,
        "boundary": (
            "Production DocumentationAgent / grounding / renderer with trusted snapshot input"
        ),
    }
    (Path(os.environ["PHASE12_EVIDENCE_DIR"]) / "parenthetical-mixed-content.json").write_text(
        json.dumps(evidence, indent=2), encoding="utf-8"
    )
    assert "WBC 99.9" not in result["content"]
