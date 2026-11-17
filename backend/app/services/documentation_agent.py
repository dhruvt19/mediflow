"""Phase 6 Documentation Agent. Generates a structured draft only — no DB writes.

Phase 7 adds bounded regeneration: the same agent revises a previous draft
using delimited human-reviewer instructions. Reviewer feedback is never
treated as authorized clinical evidence; grounding still uses only records
and citation-allow-listed knowledge.
"""

from __future__ import annotations

import json

from app.llm.grounding import ground_documentation_draft
from app.llm.prompts import (
    DOCUMENTATION_DRAFT_SYSTEM_V2,
    DOCUMENTATION_REVISION_SYSTEM_V2,
    PROMPT_DOCUMENTATION_DRAFT_V2,
    PROMPT_DOCUMENTATION_REVISION_V2,
    wrap_data_block,
    wrap_instruction_block,
)
from app.llm.schemas import DocumentationDraftOutput
from app.llm.structured import complete_structured
from app.llm.types import LlmRequest
from app.models.enums import ClinicalDocumentType
from app.orchestration.state import DocumentationResult, WorkflowState

AGENT_NAME = "documentation"


def _system_contract(instructions: str) -> str:
    """Keep the advertised contract identical to local output validation."""
    schema = json.dumps(DocumentationDraftOutput.model_json_schema(), separators=(",", ":"))
    return f"{instructions}\n\nOUTPUT JSON SCHEMA:\n{schema}"


def build_documentation_request(state: WorkflowState) -> LlmRequest:
    """Build the exact request the documentation agent sends.

    Public so a diagnostic (for example the provider latency probe) can measure
    the request the production path actually makes, without duplicating prompt
    construction. :meth:`DocumentationAgent.generate` uses this function, so
    the two cannot drift.
    """

    feedback = (state.get("reviewer_feedback") or "").strip()
    if feedback:
        return LlmRequest(
            agent_name=AGENT_NAME,
            prompt_version=PROMPT_DOCUMENTATION_REVISION_V2,
            system_prompt=_system_contract(DOCUMENTATION_REVISION_SYSTEM_V2),
            user_prompt=_build_revision_user_prompt(state, feedback),
            workflow_id=state.get("workflow_id"),
            case_id=state.get("case_id"),
            output_schema=DocumentationDraftOutput.model_json_schema(),
        )
    return LlmRequest(
        agent_name=AGENT_NAME,
        prompt_version=PROMPT_DOCUMENTATION_DRAFT_V2,
        system_prompt=_system_contract(DOCUMENTATION_DRAFT_SYSTEM_V2),
        user_prompt=_build_user_prompt(state),
        workflow_id=state.get("workflow_id"),
        case_id=state.get("case_id"),
        output_schema=DocumentationDraftOutput.model_json_schema(),
    )


class DocumentationAgent:
    def __init__(self, llm_client: object) -> None:
        self._llm = llm_client

    def generate(self, state: WorkflowState) -> DocumentationResult:
        feedback = (state.get("reviewer_feedback") or "").strip()
        request = build_documentation_request(state)
        structured, llm_result = complete_structured(
            self._llm,
            request,
            DocumentationDraftOutput,
        )
        grounded = ground_documentation_draft(
            structured,
            records=state.get("records_context"),
            knowledge=state.get("knowledge_context"),
        )
        grounded["prompt_version"] = llm_result.prompt_version
        grounded["llm_model"] = llm_result.model
        grounded["generation_attempt"] = int(state.get("regeneration_attempt") or 0)
        if feedback:
            grounded["generation_attempt"] = int(state.get("regeneration_attempt") or 0) + 1
        return DocumentationResult(**grounded)


def _authorized_data_blocks(state: WorkflowState) -> list[str]:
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
    return [
        wrap_data_block("encounter", encounter_block),
        wrap_data_block("intake", intake_block),
        wrap_data_block("patient_record", patient_block),
        wrap_data_block("retrieved_knowledge", knowledge_block),
    ]


def _build_user_prompt(state: WorkflowState) -> str:
    return "\n\n".join(
        [
            f"Task: draft a {ClinicalDocumentType.SOAP_NOTE.value} from authorized DATA only.",
            *_authorized_data_blocks(state),
            "Produce the JSON documentation draft now. Cite only chunk_ids from DATA.",
        ]
    )


def _build_revision_user_prompt(state: WorkflowState, feedback: str) -> str:
    previous = state.get("documentation_context") or {}
    previous_block = json.dumps(
        {
            "document_type": previous.get("document_type") if isinstance(previous, dict) else None,
            "content": previous.get("content") if isinstance(previous, dict) else None,
            "sections": previous.get("sections") if isinstance(previous, dict) else [],
            "missing_information": previous.get("missing_information")
            if isinstance(previous, dict)
            else [],
            "document_insufficient": previous.get("document_insufficient")
            if isinstance(previous, dict)
            else None,
        },
        default=str,
    )
    return "\n\n".join(
        [
            f"Task: revise a {ClinicalDocumentType.SOAP_NOTE.value} draft using authorized DATA "
            "and HUMAN REVIEW FEEDBACK. Feedback is an instruction, not a medical source.",
            *_authorized_data_blocks(state),
            wrap_data_block("previous_draft", previous_block),
            wrap_instruction_block("human_review_feedback", feedback),
            "Produce the JSON documentation draft now. Cite only chunk_ids from DATA. "
            "Do not copy clinical facts from HUMAN REVIEW FEEDBACK unless they already "
            "appear in DATA.",
        ]
    )
