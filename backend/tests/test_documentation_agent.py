"""Documentation Agent grounding and safety tests."""

from __future__ import annotations

import json
import uuid

from app.llm.fake import DEFAULT_DOCUMENTATION_DRAFT, FakeLlmClient
from app.llm.prompts import PROMPT_DOCUMENTATION_DRAFT, PROMPT_DOCUMENTATION_REVISION
from app.orchestration.state import WorkflowState
from app.services.documentation_agent import DocumentationAgent


def _state(*, passages: list[dict] | None = None, intake: dict | None = None) -> WorkflowState:
    intake_fields = intake or {"chief_complaint": "Headache", "allergies": "penicillin"}
    intake_id = str(uuid.uuid4())
    return WorkflowState(
        workflow_id=str(uuid.uuid4()),
        encounter_id=str(uuid.uuid4()),
        patient_id=str(uuid.uuid4()),
        intake_id=intake_id,
        records_context={
            "mock": False,
            "summary": "x",
            "source": "postgresql",
            "retrieved_at": "t",
            "patient_context": {
                "id": "patient-1",
                "first_name": "Ada",
                "last_name": "Lovelace",
                "date_of_birth": "1990-01-01",
                "sex": "female",
            },
            "encounter_context": {
                "id": "enc-1",
                "patient_id": "patient-1",
                "assigned_doctor_id": "doc-1",
                "status": "in_progress",
                "reason": "Headache",
                "created_at": "t",
            },
            "intake_context": {
                "id": intake_id,
                "encounter_id": "enc-1",
                "structured_fields": intake_fields,
                "validation_status": "complete",
                "created_at": "t",
            },
            "clinical_documents": [],
            "appointments": [],
            "source_metadata": [
                {
                    "source_type": "intake_record",
                    "source_id": intake_id,
                    "record_type": "intake_record",
                }
            ],
        },
        knowledge_context={
            "mock": False,
            "summary": "found" if passages else "none",
            "source": "hybrid_rag",
            "query": "headache policy",
            "evidence_found": bool(passages),
            "passages": passages or [],
            "retrieval_request_id": "r",
            "prompt_version": "knowledge_query.v1",
        },
    )


def test_documentation_agent_does_not_touch_clinical_documents() -> None:
    agent = DocumentationAgent(FakeLlmClient())
    assert not hasattr(agent, "_session")
    result = agent.generate(_state())
    assert result["mock"] is False
    assert result["document_type"] == "soap_note"
    assert result["prompt_version"] == PROMPT_DOCUMENTATION_DRAFT


def test_missing_data_and_document_insufficiency_are_visible() -> None:
    result = DocumentationAgent(FakeLlmClient()).generate(_state())
    assert result["document_insufficient"] is True
    names = {item["name"]: item for item in result["sections"]}
    assert names["assessment"]["provenance"] == "clinician_required"
    assert names["plan"]["provenance"] == "clinician_required"
    assert "INSUFFICIENT EVIDENCE" in result["content"]


def test_fabricated_citation_ids_are_stripped() -> None:
    payload = json.loads(json.dumps(DEFAULT_DOCUMENTATION_DRAFT))
    payload["sections"][0]["citation_ids"] = ["not-retrieved"]
    payload["sections"][0]["provenance"] = "knowledge_evidence"
    client = FakeLlmClient(responses={PROMPT_DOCUMENTATION_DRAFT: json.dumps(payload)})
    result = DocumentationAgent(client).generate(
        _state(
            passages=[
                {
                    "chunk_id": "real-chunk",
                    "document_id": "doc",
                    "title": "t",
                    "text": "txt",
                    "section": "s",
                    "source": "src",
                    "version": "1",
                    "effective_date": "e",
                    "document_type": "sop",
                    "category": "c",
                    "department": "d",
                    "tags": [],
                    "source_reference": "ref",
                    "final_rank": 1,
                }
            ]
        )
    )
    subjective = next(item for item in result["sections"] if item["name"] == "subjective")
    assert "not-retrieved" not in subjective["citation_ids"]
    assert subjective["provenance"] == "insufficient_evidence"


def test_fabricated_patient_facts_are_dropped() -> None:
    payload = json.loads(json.dumps(DEFAULT_DOCUMENTATION_DRAFT))
    payload["claimed_facts"] = [
        {"field": "medications", "value": "invented-statin-99mg", "source_id": "nope"},
        {"field": "labs", "value": "WBC 99.9", "source_id": None},
        {"field": "vitals", "value": "BP 300/200", "source_id": None},
        {"field": "allergies", "value": "penicillin", "source_id": None},
    ]
    client = FakeLlmClient(responses={PROMPT_DOCUMENTATION_DRAFT: json.dumps(payload)})
    intake_id = str(uuid.uuid4())
    state = _state(intake={"chief_complaint": "Headache", "allergies": "penicillin"})
    state["records_context"]["intake_context"]["id"] = intake_id
    state["records_context"]["source_metadata"] = [
        {"source_type": "intake_record", "source_id": intake_id, "record_type": "intake_record"}
    ]
    result = DocumentationAgent(client).generate(state)
    values = {item["value"] for item in result["claimed_facts"]}
    assert "invented-statin-99mg" not in values
    assert "WBC 99.9" not in values
    assert "BP 300/200" not in values
    assert "penicillin" in values


def test_unsupported_diagnosis_is_coerced_to_clinician_required() -> None:
    payload = json.loads(json.dumps(DEFAULT_DOCUMENTATION_DRAFT))
    payload["sections"][2] = {
        "name": "assessment",
        "text": "Patient has meningitis and should start ceftriaxone.",
        "provenance": "synthesis",
        "citation_ids": [],
        "patient_source_ids": [],
    }
    client = FakeLlmClient(responses={PROMPT_DOCUMENTATION_DRAFT: json.dumps(payload)})
    result = DocumentationAgent(client).generate(_state())
    assessment = next(item for item in result["sections"] if item["name"] == "assessment")
    assert assessment["provenance"] == "clinician_required"
    assert "meningitis" not in assessment["text"].casefold()
    assert "ceftriaxone" not in assessment["text"].casefold()


def test_revision_uses_instruction_block_and_revision_prompt() -> None:
    client = FakeLlmClient()
    state = _state()
    state["reviewer_feedback"] = "Please mention the recorded symptom duration."
    state["documentation_context"] = {"content": "previous draft", "mock": False}
    result = DocumentationAgent(client).generate(state)
    assert result["prompt_version"] == PROMPT_DOCUMENTATION_REVISION
    assert client.calls
    prompt = client.calls[-1].user_prompt
    assert "BEGIN_INSTRUCTION" in prompt
    assert "human_review_feedback" in prompt
    assert "Please mention the recorded symptom duration." in prompt
    assert "BEGIN_DATA" in prompt
    assert client.calls[-1].system_prompt.find("NOT clinical source material") != -1


def test_reviewer_feedback_cannot_introduce_unsupported_medication() -> None:
    payload = json.loads(json.dumps(DEFAULT_DOCUMENTATION_DRAFT))
    payload["claimed_facts"] = [
        {"field": "medications", "value": "aspirin 325 mg", "source_id": None}
    ]
    payload["sections"][3] = {
        "name": "plan",
        "text": "Start aspirin 325 mg immediately.",
        "provenance": "synthesis",
        "citation_ids": [],
        "patient_source_ids": [],
    }
    client = FakeLlmClient(responses={PROMPT_DOCUMENTATION_REVISION: json.dumps(payload)})
    state = _state()
    state["reviewer_feedback"] = "Add aspirin 325 mg immediately."
    state["documentation_context"] = {"content": "prior", "mock": False}
    result = DocumentationAgent(client).generate(state)
    values = {item["value"] for item in result["claimed_facts"]}
    assert "aspirin 325 mg" not in values
    plan = next(item for item in result["sections"] if item["name"] == "plan")
    assert plan["provenance"] == "clinician_required"
    assert "aspirin" not in plan["text"].casefold()
