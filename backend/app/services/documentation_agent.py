"""Phase 6 Documentation Agent. Generates a structured draft only — no DB writes."""

from __future__ import annotations

import json

from app.llm.grounding import ground_documentation_draft
from app.llm.prompts import (
    DOCUMENTATION_DRAFT_SYSTEM,
    PROMPT_DOCUMENTATION_DRAFT_V1,
    wrap_data_block,
)
from app.llm.schemas import DocumentationDraftOutput
from app.llm.structured import complete_structured
from app.llm.types import LlmRequest
from app.models.enums import ClinicalDocumentType
from app.orchestration.state import DocumentationResult, WorkflowState

AGENT_NAME = "documentation"


class DocumentationAgent:
    def __init__(self, llm_client: object) -> None:
        self._llm = llm_client

    def generate(self, state: WorkflowState) -> DocumentationResult:
        structured, llm_result = complete_structured(
            self._llm,
            LlmRequest(
                agent_name=AGENT_NAME,
                prompt_version=PROMPT_DOCUMENTATION_DRAFT_V1,
                system_prompt=DOCUMENTATION_DRAFT_SYSTEM,
                user_prompt=_build_user_prompt(state),
                workflow_id=state.get("workflow_id"),
            ),
            DocumentationDraftOutput,
        )
        grounded = ground_documentation_draft(
            structured,
            records=state.get("records_context"),
            knowledge=state.get("knowledge_context"),
        )
        grounded["prompt_version"] = llm_result.prompt_version
        return DocumentationResult(**grounded)


def _build_user_prompt(state: WorkflowState) -> str:
    records = state.get("records_context") or {}
    knowledge = state.get("knowledge_context") or {}
    patient = records.get("patient_context") or {}
    encounter = records.get("encounter_context") or {}
    intake = records.get("intake_context") or {}
    appointments = records.get("appointments") or []
    source_metadata = records.get("source_metadata") or []

    patient_block = json.dumps(
        {
            "id": patient.get("id") if isinstance(patient, dict) else None,
            "first_name": patient.get("first_name") if isinstance(patient, dict) else None,
            "last_name": patient.get("last_name") if isinstance(patient, dict) else None,
            "date_of_birth": patient.get("date_of_birth") if isinstance(patient, dict) else None,
            "sex": patient.get("sex") if isinstance(patient, dict) else None,
        },
        default=str,
    )
    encounter_block = json.dumps(
        {
            "id": encounter.get("id") if isinstance(encounter, dict) else None,
            "reason": encounter.get("reason") if isinstance(encounter, dict) else None,
            "status": encounter.get("status") if isinstance(encounter, dict) else None,
            "source_metadata": source_metadata,
            "appointments": [
                {
                    "id": item.get("id"),
                    "status": item.get("status"),
                    "reason": item.get("reason"),
                    "scheduled_start": item.get("scheduled_start"),
                    "scheduled_end": item.get("scheduled_end"),
                }
                for item in appointments
                if isinstance(item, dict)
            ],
        },
        default=str,
    )
    intake_block = json.dumps(
        {
            "id": intake.get("id") if isinstance(intake, dict) else None,
            "structured_fields": intake.get("structured_fields")
            if isinstance(intake, dict)
            else {},
            "validation_status": intake.get("validation_status")
            if isinstance(intake, dict)
            else None,
        },
        default=str,
    )
    passages = []
    for item in knowledge.get("passages") or []:
        passages.append(
            {
                "chunk_id": item.get("chunk_id"),
                "document_id": item.get("document_id"),
                "title": item.get("title"),
                "section": item.get("section"),
                "version": item.get("version"),
                "source_reference": item.get("source_reference"),
                "text": item.get("text"),
                "final_rank": item.get("final_rank"),
            }
        )
    knowledge_block = json.dumps(
        {
            "evidence_found": knowledge.get("evidence_found"),
            "query": knowledge.get("query"),
            "passages": passages,
        },
        default=str,
    )
    return "\n\n".join(
        [
            f"Task: draft a {ClinicalDocumentType.SOAP_NOTE.value} from authorized DATA only.",
            wrap_data_block("encounter", encounter_block),
            wrap_data_block("intake", intake_block),
            wrap_data_block("patient_record", patient_block),
            wrap_data_block("retrieved_knowledge", knowledge_block),
            "Produce the JSON documentation draft now. Cite only chunk_ids from DATA.",
        ]
    )
