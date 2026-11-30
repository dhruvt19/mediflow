"""Read side of workflow orchestration: checkpoint readings and public DTOs.

Pure functions over a LangGraph ``StateSnapshot`` and the persisted draft
revisions. Nothing here reads or writes the database: the caller -
:class:`app.services.workflow_orchestration_service.WorkflowOrchestrationService`
- loads the rows and owns authorization and transactions.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, TypeGuard

from langgraph.types import StateSnapshot
from pydantic import TypeAdapter

from app.models.document_revision import DocumentRevision
from app.models.enums import AuditAction, UserRole
from app.models.user import User
from app.orchestration.state import WorkflowStage
from app.schemas.workflow import (
    CitedPassagePublic,
    DocumentationDraftPublic,
    DocumentationSectionPublic,
    DocumentRevisionPublic,
    HumanReviewRequestPublic,
    KnowledgeEvidencePublic,
    KnowledgePassagePublic,
    WorkflowPublic,
    WorkflowStatus,
)

__all__ = [
    "HUMAN_REVIEW_INTERRUPT_TYPE",
    "draft_dict_from_revision",
    "draft_public",
    "is_assigned_doctor",
    "is_real_draft",
    "is_waiting_for_review",
    "knowledge_public",
    "map_status",
    "revision_public",
    "terminal_audit_action",
    "uuid_or_none",
    "workflow_public",
]

HUMAN_REVIEW_INTERRUPT_TYPE = "human_review_required"

#: LangGraph records ``StateSnapshot.created_at`` as ISO-8601 text. Parsed with
#: the same validator ``WorkflowPublic.updated_at`` applies to it.
_CHECKPOINT_TIME: TypeAdapter[datetime | None] = TypeAdapter(datetime | None)


def is_assigned_doctor(user: User, encounter: object) -> bool:
    """Clinical review actions belong to the encounter's assigned doctor (AUD-015)."""

    return user.role is UserRole.DOCTOR and user.id == getattr(
        encounter, "assigned_doctor_id", None
    )


def is_real_draft(draft: object) -> TypeGuard[dict[str, Any]]:
    if not isinstance(draft, dict):
        return False
    if draft.get("mock") is True:
        return False
    content = str(draft.get("content") or "").strip()
    return bool(content)


def uuid_or_none(value: object) -> uuid.UUID | None:
    if value is None or value == "":
        return None
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError):
        return None


def is_waiting_for_review(snapshot: StateSnapshot) -> bool:
    return any(
        isinstance(item.value, dict) and item.value.get("type") == HUMAN_REVIEW_INTERRUPT_TYPE
        for item in snapshot.interrupts
    )


def map_status(snapshot: StateSnapshot) -> tuple[WorkflowStatus, dict[str, Any] | None]:
    values = snapshot.values or {}

    for item in snapshot.interrupts:
        if isinstance(item.value, dict) and item.value.get("type") == (HUMAN_REVIEW_INTERRUPT_TYPE):
            return WorkflowStatus.WAITING_FOR_HUMAN_REVIEW, item.value

    if values.get("error"):
        return WorkflowStatus.FAILED, None

    stage = values.get("current_stage")
    if stage == WorkflowStage.REJECTED:
        return WorkflowStatus.REJECTED, None

    if not snapshot.next:
        return WorkflowStatus.COMPLETED, None

    if stage is None:
        return WorkflowStatus.CREATED, None

    return WorkflowStatus.RUNNING, None


def terminal_audit_action(snapshot: StateSnapshot) -> AuditAction | None:
    """The audit action for a finished workflow; ``None`` while it runs or waits."""

    if snapshot.next:
        return None
    values = snapshot.values or {}
    if values.get("current_stage") == WorkflowStage.REJECTED:
        return AuditAction.WORKFLOW_REJECTED
    if values.get("error"):
        return AuditAction.WORKFLOW_FAILED
    return AuditAction.WORKFLOW_COMPLETED


def workflow_public(
    workflow_id: uuid.UUID,
    *,
    encounter_id: uuid.UUID,
    snapshot: StateSnapshot,
    latest: DocumentRevision | None,
    max_attempts: int,
) -> WorkflowPublic:
    """The public view of one workflow from its snapshot and latest revision."""

    status, pending_review_payload = map_status(snapshot)
    pending_review = None
    if pending_review_payload is not None:
        pending_review = HumanReviewRequestPublic(
            type=pending_review_payload["type"],
            workflow_id=uuid.UUID(pending_review_payload["workflow_id"]),
            encounter_id=uuid.UUID(pending_review_payload["encounter_id"]),
            clinical_document_id=(
                uuid.UUID(pending_review_payload["clinical_document_id"])
                if pending_review_payload.get("clinical_document_id")
                else None
            ),
            message=pending_review_payload["message"],
        )

    values = snapshot.values or {}
    clinical_document_id = uuid_or_none(values.get("clinical_document_id"))
    if latest is not None and latest.clinical_document_id is not None:
        clinical_document_id = latest.clinical_document_id
    documentation_draft = None
    knowledge_evidence = None
    if status is WorkflowStatus.WAITING_FOR_HUMAN_REVIEW:
        if latest is not None:
            documentation_draft = draft_public(draft_dict_from_revision(latest))
        else:
            documentation_draft = draft_public(values.get("documentation_context"))
        knowledge_evidence = knowledge_public(values.get("knowledge_context"))

    attempt = latest.generation_attempt if latest is not None else 0
    return WorkflowPublic(
        workflow_id=workflow_id,
        encounter_id=encounter_id,
        status=status,
        current_stage=values.get("current_stage"),
        updated_at=_CHECKPOINT_TIME.validate_python(snapshot.created_at),
        pending_review=pending_review,
        clinical_document_id=clinical_document_id,
        documentation_draft=documentation_draft,
        knowledge_evidence=knowledge_evidence,
        regeneration_attempt=attempt,
        max_regeneration_attempts=max_attempts,
        regeneration_limit_reached=attempt >= max_attempts,
        current_revision_id=latest.id if latest is not None else None,
    )


def _section_public(item: dict[str, Any]) -> DocumentationSectionPublic:
    return DocumentationSectionPublic(
        name=str(item.get("name") or ""),
        text=str(item.get("text") or ""),
        provenance=str(item.get("provenance") or ""),
        citation_ids=[str(cid) for cid in item.get("citation_ids") or []],
        patient_source_ids=[str(sid) for sid in item.get("patient_source_ids") or []],
    )


def draft_public(draft: object) -> DocumentationDraftPublic | None:
    if not isinstance(draft, dict) or draft.get("mock") is True:
        return None
    sections = [
        _section_public(item) for item in draft.get("sections") or [] if isinstance(item, dict)
    ]
    return DocumentationDraftPublic(
        document_type=str(draft.get("document_type") or "soap_note"),
        content=str(draft.get("content") or ""),
        sections=sections,
        missing_information=[str(item) for item in draft.get("missing_information") or []],
        document_insufficient=bool(draft.get("document_insufficient")),
        prompt_version=draft.get("prompt_version"),
        llm_model=draft.get("llm_model"),
        llm_provider=draft.get("llm_provider"),
        prompt_sha256=draft.get("prompt_sha256"),
    )


def knowledge_public(knowledge: object) -> KnowledgeEvidencePublic | None:
    if not isinstance(knowledge, dict) or knowledge.get("mock") is True:
        return KnowledgeEvidencePublic(evidence_found=False, query=None, passages=[])
    passages = []
    for item in knowledge.get("passages") or []:
        if not isinstance(item, dict) or not item.get("chunk_id"):
            continue
        passages.append(
            KnowledgePassagePublic(
                chunk_id=str(item.get("chunk_id")),
                document_id=str(item.get("document_id") or ""),
                title=str(item.get("title") or ""),
                section=str(item.get("section") or ""),
                version=str(item.get("version") or ""),
                source_reference=str(item.get("source_reference") or ""),
                final_rank=item.get("final_rank")
                if isinstance(item.get("final_rank"), int)
                else None,
            )
        )
    query = knowledge.get("query")
    return KnowledgeEvidencePublic(
        evidence_found=bool(knowledge.get("evidence_found")),
        query=str(query) if query else None,
        passages=passages,
    )


def draft_dict_from_revision(revision: DocumentRevision) -> dict[str, Any]:
    payload = revision.structured_payload or {}
    return {
        "mock": False,
        "content": revision.content,
        "document_type": payload.get("document_type") or "soap_note",
        "sections": payload.get("sections") or [],
        "missing_information": payload.get("missing_information") or [],
        "document_insufficient": bool(payload.get("document_insufficient")),
        "claimed_facts": payload.get("claimed_facts") or [],
        "prompt_version": revision.prompt_version,
        "llm_model": revision.llm_model,
        "llm_provider": revision.llm_provider,
        "prompt_sha256": revision.prompt_sha256,
        "generation_attempt": revision.generation_attempt,
    }


def revision_public(revision: DocumentRevision) -> DocumentRevisionPublic:
    payload = getattr(revision, "structured_payload", None) or {}
    sections = [
        _section_public(item) for item in payload.get("sections") or [] if isinstance(item, dict)
    ]
    return DocumentRevisionPublic(
        id=revision.id,
        workflow_id=revision.workflow_id,
        encounter_id=revision.encounter_id,
        clinical_document_id=revision.clinical_document_id,
        version_number=revision.version_number,
        generation_attempt=revision.generation_attempt,
        content=revision.content,
        document_type=payload.get("document_type"),
        sections=sections,
        missing_information=[str(item) for item in payload.get("missing_information") or []],
        document_insufficient=bool(payload.get("document_insufficient")),
        cited_passages=[
            CitedPassagePublic.model_validate(item)
            for item in payload.get("cited_passages") or []
            if isinstance(item, dict) and item.get("chunk_id")
        ],
        prompt_version=revision.prompt_version,
        llm_model=revision.llm_model,
        llm_provider=revision.llm_provider,
        prompt_sha256=revision.prompt_sha256,
        source_revision_id=revision.source_revision_id,
        reviewer_feedback=revision.reviewer_feedback,
        reviewer_id=revision.reviewer_id,
        created_at=revision.created_at,
    )
