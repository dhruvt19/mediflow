"""Clinical document endpoints.

RBAC (Phase 2 plan, Sections 8/10/12 confirmed decisions): only the doctor
assigned to a document's encounter may author, edit, submit, finalize,
reject, or reopen it — the same doctor is both drafter and approver of
their own documents. Admins have read-only access.

Two routers: one nested under an encounter (create/list), one flat by
document id (retrieve/edit/transition), since transition actions don't
need the encounter id in the URL.
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse

from app.api.v1.idempotency_helper import run_idempotent
from app.dependencies.access_audit import get_access_audit_service
from app.dependencies.idempotency import get_idempotency_key
from app.dependencies.rbac import require_any_role, require_doctor
from app.dependencies.services import get_clinical_document_service, get_idempotency_service
from app.models.enums import AuditAction, ClinicalDocumentStatus
from app.models.user import User
from app.schemas.clinical_document import (
    ClinicalDocumentCreate,
    ClinicalDocumentPublic,
    ClinicalDocumentReject,
    ClinicalDocumentTransition,
    ClinicalDocumentUpdate,
)
from app.schemas.pagination import Page, PaginationParams, pagination_params
from app.services.access_audit_service import AccessAuditService
from app.services.clinical_document_service import ClinicalDocumentService
from app.services.idempotency_service import IdempotencyService

router = APIRouter(
    prefix="/encounters/{encounter_id}/clinical-documents", tags=["clinical-documents"]
)
document_router = APIRouter(prefix="/clinical-documents", tags=["clinical-documents"])


@router.post("", status_code=status.HTTP_201_CREATED)
def create_clinical_document(
    encounter_id: uuid.UUID,
    payload: ClinicalDocumentCreate,
    current_user: User = Depends(require_doctor),
    document_service: ClinicalDocumentService = Depends(get_clinical_document_service),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
) -> JSONResponse:
    def _operation() -> tuple[int, dict[str, Any]]:
        document = document_service.create_document(
            encounter_id, payload, current_user=current_user
        )
        body = ClinicalDocumentPublic.model_validate(document).model_dump(mode="json")
        return status.HTTP_201_CREATED, body

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint=f"POST /api/v1/encounters/{encounter_id}/clinical-documents",
        payload=payload.model_dump(mode="json"),
        operation=_operation,
        authorize=lambda: document_service.authorize_encounter(
            encounter_id, current_user=current_user
        ),
    )


@router.get("", response_model=Page[ClinicalDocumentPublic])
def list_clinical_documents(
    encounter_id: uuid.UUID,
    pagination: PaginationParams = Depends(pagination_params),
    current_user: User = Depends(require_any_role),
    document_service: ClinicalDocumentService = Depends(get_clinical_document_service),
    access_audit: AccessAuditService = Depends(get_access_audit_service),
) -> Page[ClinicalDocumentPublic]:
    items, total = document_service.list_for_encounter(
        encounter_id, limit=pagination.limit, offset=pagination.offset, current_user=current_user
    )
    access_audit.record_list(
        actor=current_user,
        action=AuditAction.ENCOUNTER_CLINICAL_DOCUMENTS_LISTED,
        entity_type="encounter",
        entity_id=encounter_id,
        result_count=len(items),
    )
    return Page(
        items=[ClinicalDocumentPublic.model_validate(item) for item in items],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@document_router.get("", response_model=Page[ClinicalDocumentPublic])
def list_clinical_documents_scoped(
    status_filter: ClinicalDocumentStatus | None = None,
    pagination: PaginationParams = Depends(pagination_params),
    current_user: User = Depends(require_any_role),
    document_service: ClinicalDocumentService = Depends(get_clinical_document_service),
) -> Page[ClinicalDocumentPublic]:
    """Cross-encounter document list — the review queue.

    Doctors receive only documents on encounters assigned to them; admins
    receive all. Ordered longest-waiting first (``updated_at ASC``) so the
    queue drains FIFO. Read-only: no audit event, matching every other
    list endpoint.
    """

    items, total = document_service.list_scoped(
        status=status_filter,
        limit=pagination.limit,
        offset=pagination.offset,
        current_user=current_user,
    )
    return Page(
        items=[ClinicalDocumentPublic.model_validate(item) for item in items],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@document_router.get("/{document_id}", response_model=ClinicalDocumentPublic)
def get_clinical_document(
    document_id: uuid.UUID,
    current_user: User = Depends(require_any_role),
    document_service: ClinicalDocumentService = Depends(get_clinical_document_service),
    access_audit: AccessAuditService = Depends(get_access_audit_service),
) -> ClinicalDocumentPublic:
    document = document_service.get_document(document_id, current_user=current_user)
    access_audit.record_read(
        actor=current_user,
        action=AuditAction.CLINICAL_DOCUMENT_VIEWED,
        entity_type="clinical_document",
        entity_id=document.id,
        metadata={"encounter_id": str(document.encounter_id)},
    )
    return ClinicalDocumentPublic.model_validate(document)


@document_router.patch("/{document_id}")
def update_clinical_document(
    document_id: uuid.UUID,
    payload: ClinicalDocumentUpdate,
    current_user: User = Depends(require_doctor),
    document_service: ClinicalDocumentService = Depends(get_clinical_document_service),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
) -> JSONResponse:
    def _operation() -> tuple[int, dict[str, Any]]:
        document = document_service.update_content(document_id, payload, current_user=current_user)
        body = ClinicalDocumentPublic.model_validate(document).model_dump(mode="json")
        return status.HTTP_200_OK, body

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint=f"PATCH /api/v1/clinical-documents/{document_id}",
        payload=payload.model_dump(mode="json"),
        operation=_operation,
        authorize=lambda: document_service.get_document(document_id, current_user=current_user),
    )


@document_router.post("/{document_id}/submit")
def submit_clinical_document(
    document_id: uuid.UUID,
    payload: ClinicalDocumentTransition,
    current_user: User = Depends(require_doctor),
    document_service: ClinicalDocumentService = Depends(get_clinical_document_service),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
) -> JSONResponse:
    def _operation() -> tuple[int, dict[str, Any]]:
        document = document_service.submit_for_review(
            document_id, payload.version, current_user=current_user
        )
        body = ClinicalDocumentPublic.model_validate(document).model_dump(mode="json")
        return status.HTTP_200_OK, body

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint=f"POST /api/v1/clinical-documents/{document_id}/submit",
        payload=payload.model_dump(mode="json"),
        operation=_operation,
        authorize=lambda: document_service.get_document(document_id, current_user=current_user),
    )


@document_router.post("/{document_id}/finalize")
def finalize_clinical_document(
    document_id: uuid.UUID,
    payload: ClinicalDocumentTransition,
    current_user: User = Depends(require_doctor),
    document_service: ClinicalDocumentService = Depends(get_clinical_document_service),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
) -> JSONResponse:
    def _operation() -> tuple[int, dict[str, Any]]:
        document = document_service.finalize(
            document_id, payload.version, current_user=current_user
        )
        body = ClinicalDocumentPublic.model_validate(document).model_dump(mode="json")
        return status.HTTP_200_OK, body

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint=f"POST /api/v1/clinical-documents/{document_id}/finalize",
        payload=payload.model_dump(mode="json"),
        operation=_operation,
        authorize=lambda: document_service.get_document(document_id, current_user=current_user),
    )


@document_router.post("/{document_id}/reject")
def reject_clinical_document(
    document_id: uuid.UUID,
    payload: ClinicalDocumentReject,
    current_user: User = Depends(require_doctor),
    document_service: ClinicalDocumentService = Depends(get_clinical_document_service),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
) -> JSONResponse:
    def _operation() -> tuple[int, dict[str, Any]]:
        document = document_service.reject(
            document_id, payload.version, reason=payload.reason, current_user=current_user
        )
        body = ClinicalDocumentPublic.model_validate(document).model_dump(mode="json")
        return status.HTTP_200_OK, body

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint=f"POST /api/v1/clinical-documents/{document_id}/reject",
        payload=payload.model_dump(mode="json"),
        operation=_operation,
        authorize=lambda: document_service.get_document(document_id, current_user=current_user),
    )


@document_router.post("/{document_id}/reopen")
def reopen_clinical_document(
    document_id: uuid.UUID,
    payload: ClinicalDocumentTransition,
    current_user: User = Depends(require_doctor),
    document_service: ClinicalDocumentService = Depends(get_clinical_document_service),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
) -> JSONResponse:
    def _operation() -> tuple[int, dict[str, Any]]:
        document = document_service.reopen(document_id, payload.version, current_user=current_user)
        body = ClinicalDocumentPublic.model_validate(document).model_dump(mode="json")
        return status.HTTP_200_OK, body

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint=f"POST /api/v1/clinical-documents/{document_id}/reopen",
        payload=payload.model_dump(mode="json"),
        operation=_operation,
        authorize=lambda: document_service.get_document(document_id, current_user=current_user),
    )
