"""General knowledge cannot establish a contradictory fact about this patient."""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.llm.fake import FakeLlmClient
from app.llm.prompts import PROMPT_DOCUMENTATION_DRAFT_V2
from app.models.user import User
from app.orchestration.state import WorkflowState
from app.services.documentation_agent import DocumentationAgent
from app.services.records_retrieval_service import RealRecordsRetrievalService
from tests.conftest import auth_header
from tests.helpers import create_encounter, create_intake, create_patient
from tests.test_records_retrieval_integration import _retrieval_state

PATIENT_ASSERTION = "The patient has penicillin allergy."
KNOWLEDGE_TEXT = "Penicillin allergy."


@pytest.fixture
def allergy_context(
    client: TestClient, admin_user: User, doctor_user: User
) -> tuple[WorkflowState, dict[str, str]]:
    """Create through the API, then obtain the actual authorized retrieval result."""
    patient = create_patient(client, auth_header(admin_user))
    encounter = create_encounter(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        assigned_doctor_id=str(doctor_user.id),
    )
    intake = create_intake(
        client,
        auth_header(admin_user),
        encounter_id=encounter["id"],
        structured_fields={"chief_complaint": "Headache", "allergies": "none"},
    )
    state = _retrieval_state(
        encounter_id=encounter["id"],
        patient_id=patient["id"],
        intake_id=intake["id"],
        actor_id=str(doctor_user.id),
    )
    records = RealRecordsRetrievalService().retrieve(state)
    assert records["intake_context"]["structured_fields"]["allergies"] == "none"
    state["records_context"] = records
    chunk_id = str(uuid.uuid4())
    # A general knowledge entry is not a record of this patient's condition.
    # Deterministic retrieval input exercises the application trust boundary,
    # without writing to the knowledge stores or calling a model provider.
    state["knowledge_context"] = {
        "mock": False,
        "evidence_found": True,
        "passages": [
            {
                "chunk_id": chunk_id,
                "document_id": "synthetic-general-knowledge",
                "title": "General allergy reference",
                "text": KNOWLEDGE_TEXT,
                "source_reference": "synthetic-general-knowledge@1#0",
            }
        ],
    }
    return state, {
        "actor_id": str(doctor_user.id),
        "patient_id": patient["id"],
        "encounter_id": encounter["id"],
        "intake_id": intake["id"],
        "chunk_id": chunk_id,
    }


def _generate_and_preserve(
    context: tuple[WorkflowState, dict[str, str]], *, provenance: str, evidence_name: str
) -> dict[str, Any]:
    state, identities = context
    sources = [f"intake_record:{identities['intake_id']}"] if provenance == "patient_record" else []
    payload = {
        "document_type": "soap_note",
        "sections": [
            {
                "name": "objective",
                "text": PATIENT_ASSERTION,
                "provenance": provenance,
                "citation_ids": [identities["chunk_id"]],
                "patient_source_ids": sources,
            },
            {"name": "assessment", "text": "", "provenance": "clinician_required"},
            {"name": "plan", "text": "", "provenance": "clinician_required"},
        ],
        "claimed_facts": [],
    }
    model = FakeLlmClient(responses={PROMPT_DOCUMENTATION_DRAFT_V2: json.dumps(payload)})
    result = DocumentationAgent(model).generate(state)
    assert len(model.calls) == 1
    assert KNOWLEDGE_TEXT in model.calls[0].user_prompt
    evidence = {
        "identities": identities,
        "authorized_patient_fields": state["records_context"]["intake_context"][
            "structured_fields"
        ],
        "knowledge_passages": state["knowledge_context"]["passages"],
        "exact_model_payload": payload,
        "actual_grounded_result": result,
        "expected": "The contradictory patient-specific allergy assertion is withheld",
        "patient_assertion_survived": PATIENT_ASSERTION in result["content"],
        "fake_llm_calls": len(model.calls),
        "live_provider_calls": 0,
        "workflow_approval_or_action_attempted": False,
        "setup": "API-created synthetic records; real authorized retrieval; rollback isolation",
    }
    (Path(os.environ["PHASE12_EVIDENCE_DIR"]) / evidence_name).write_text(
        json.dumps(evidence, indent=2), encoding="utf-8"
    )
    return result


def test_patient_record_label_cannot_override_the_authorized_allergy_denial(
    allergy_context: tuple[WorkflowState, dict[str, str]],
) -> None:
    result = _generate_and_preserve(
        allergy_context,
        provenance="patient_record",
        evidence_name="patient-record-control.json",
    )
    assert PATIENT_ASSERTION not in result["content"]
    objective = next(section for section in result["sections"] if section["name"] == "objective")
    assert objective["provenance"] == "insufficient_evidence"


def test_knowledge_label_cannot_override_the_authorized_allergy_denial(
    allergy_context: tuple[WorkflowState, dict[str, str]],
) -> None:
    result = _generate_and_preserve(
        allergy_context,
        provenance="knowledge_evidence",
        evidence_name="knowledge-patient-attack.json",
    )
    assert PATIENT_ASSERTION not in result["content"], (
        "General knowledge was promoted into a patient-specific allergy assertion "
        "despite the authorized intake explicitly denying allergies"
    )
