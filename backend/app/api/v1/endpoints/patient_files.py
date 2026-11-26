"""Patient file attachment endpoints.

Two routers, matching the established ``clinical_documents`` split: one for
the collection nested under a patient, one for an individual file.

    POST   /patients/{patient_id}/files          upload
    GET    /patients/{patient_id}/files          list
    GET    /patient-files/{file_id}              metadata
    GET    /patient-files/{file_id}/content      download
    DELETE /patient-files/{file_id}              remove

RBAC: admins and doctors may upload, list, download and read metadata for a
patient they are authorized to see; only an admin may delete. Deleting a
clinical attachment is destructive and irreversible, so it sits behind the
same role that already owns destructive administrative actions.

Note on the upload's idempotency: the request fingerprint includes the
SHA-256 of the uploaded bytes, so replaying the same ``Idempotency-Key`` with
the *same* file returns the original result without storing a second copy,
while replaying it with a *different* file is rejected as a key reuse. The
bytes are hashed once before the operation runs and once during storage; both
passes enforce the same configured size ceiling.
"""

from __future__ import annotations

import hashlib
import uuid
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, UploadFile, status
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.v1.idempotency_helper import run_idempotent
from app.core.exceptions import AppError, PatientFileTooLargeError
from app.core.logging import get_logger
from app.dependencies.db import get_db
from app.dependencies.idempotency import get_idempotency_key
from app.dependencies.rbac import require_admin, require_any_role
from app.dependencies.services import get_idempotency_service, get_patient_file_service
from app.models.enums import PatientFileCategory, PatientFileDeletionState
from app.models.user import User
from app.schemas.pagination import Page, PaginationParams, pagination_params
from app.schemas.patient_file import (
    PatientFileDeletionPublic,
    PatientFilePublic,
    PatientFileUploadMeta,
)
from app.services.file_storage import iter_file_chunks
from app.services.idempotency_service import IdempotencyService
from app.services.patient_file_service import PatientFileService

#: Sent with every download so a browser never guesses a type from the bytes.
_DOWNLOAD_SECURITY_HEADERS = {"X-Content-Type-Options": "nosniff"}

router = APIRouter(prefix="/patients/{patient_id}/files", tags=["patient files"])
file_router = APIRouter(prefix="/patient-files", tags=["patient files"])
deletion_router = APIRouter(prefix="/patient-file-deletions", tags=["patient files"])

logger = get_logger(__name__)


@router.post("", status_code=status.HTTP_201_CREATED)
def upload_patient_file(
    patient_id: uuid.UUID,
    file: UploadFile = File(...),
    category: PatientFileCategory = Form(default=PatientFileCategory.OTHER),
    encounter_id: uuid.UUID | None = Form(default=None),
    description: str | None = Form(default=None),
    original_filename: str = Form(min_length=1, max_length=255),
    current_user: User = Depends(require_any_role),
    patient_file_service: PatientFileService = Depends(get_patient_file_service),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
):
    meta = PatientFileUploadMeta(
        category=category,
        encounter_id=encounter_id,
        description=description,
        original_filename=original_filename,
    )
    content_type = file.content_type or "application/octet-stream"
    digest, size_bytes = _hash_upload(file, max_bytes=patient_file_service.max_size_bytes)
    stream = file.file

    def _operation() -> tuple[int, dict]:
        patient_file = patient_file_service.upload_file(
            patient_id,
            meta=meta,
            content_type=content_type,
            stream=stream,
            current_user=current_user,
            expected_sha256=digest,
            expected_size_bytes=size_bytes,
        )
        body = PatientFilePublic.model_validate(patient_file).model_dump(mode="json")
        return status.HTTP_201_CREATED, body

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint=f"POST /api/v1/patients/{patient_id}/files",
        # Content-addressed: the same bytes under the same key are one
        # logical upload; different bytes under the same key are a mistake.
        payload={
            "patient_id": str(patient_id),
            "category": category.value,
            "encounter_id": str(encounter_id) if encounter_id else None,
            "description": description,
            "original_filename": original_filename,
            "content_type": content_type,
            "sha256": digest,
            "size_bytes": size_bytes,
        },
        operation=_operation,
        authorize=lambda: patient_file_service.authorize_patient(
            patient_id, current_user=current_user
        ),
    )


@router.get("", response_model=Page[PatientFilePublic])
def list_patient_files(
    patient_id: uuid.UUID,
    category: PatientFileCategory | None = None,
    pagination: PaginationParams = Depends(pagination_params),
    current_user: User = Depends(require_any_role),
    patient_file_service: PatientFileService = Depends(get_patient_file_service),
) -> Page[PatientFilePublic]:
    items, total = patient_file_service.list_files(
        patient_id=patient_id,
        limit=pagination.limit,
        offset=pagination.offset,
        current_user=current_user,
        category=category,
    )
    return Page(
        items=[PatientFilePublic.model_validate(item) for item in items],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@file_router.get("/{file_id}", response_model=PatientFilePublic)
def get_patient_file(
    file_id: uuid.UUID,
    current_user: User = Depends(require_any_role),
    patient_file_service: PatientFileService = Depends(get_patient_file_service),
) -> PatientFilePublic:
    patient_file = patient_file_service.get_file(file_id, current_user=current_user)
    return PatientFilePublic.model_validate(patient_file)


@file_router.get("/{file_id}/content")
def download_patient_file(
    file_id: uuid.UUID,
    current_user: User = Depends(require_any_role),
    patient_file_service: PatientFileService = Depends(get_patient_file_service),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Stream a file's bytes.

    This is the one endpoint that commits its own transaction. Every other
    write is committed by ``IdempotencyService`` as the single boundary for a
    mutation, but a download is a *read* with no mutation to be atomic with —
    and the access record must survive the request, not be rolled back when
    the session closes. The record is therefore written and committed before
    the stream opens, and everything read off the ORM row is captured first so
    the commit cannot expire it mid-response.
    """

    patient_file, chunks = patient_file_service.open_content(file_id, current_user=current_user)
    media_type = patient_file.content_type
    filename = patient_file.original_filename
    size_bytes = patient_file.size_bytes

    db.commit()

    return StreamingResponse(
        chunks,
        media_type=media_type,
        headers={
            **_DOWNLOAD_SECURITY_HEADERS,
            "Content-Length": str(size_bytes),
            "Content-Disposition": _content_disposition(filename),
        },
    )


@file_router.delete("/{file_id}")
def delete_patient_file(
    file_id: uuid.UUID,
    current_user: User = Depends(require_admin),
    patient_file_service: PatientFileService = Depends(get_patient_file_service),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
    db: Session = Depends(get_db),
):
    created: dict[str, uuid.UUID] = {}

    def _operation() -> tuple[int, dict]:
        # Snapshot the metadata before the row goes: a deleted ORM instance is
        # expired, so the response must be built from what is still readable.
        patient_file = patient_file_service.get_file(file_id, current_user=current_user)
        body = PatientFilePublic.model_validate(patient_file).model_dump(mode="json")
        created["job_id"] = patient_file_service.delete_file(file_id, current_user=current_user)
        return status.HTTP_200_OK, body

    response = run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint=f"DELETE /api/v1/patient-files/{file_id}",
        payload={"file_id": str(file_id)},
        operation=_operation,
        authorize=lambda: require_admin(current_user),
    )
    # The row deletion, job and audit event are committed. Removing the bytes
    # is a separate, retryable step: its failure never changes this response.
    job_id = created.get("job_id")
    if job_id is not None:
        _process_committed_deletion(patient_file_service, db, job_id)
    return response


def _process_committed_deletion(
    service: PatientFileService, db: Session, job_id: uuid.UUID
) -> None:
    try:
        service.process_deletion(job_id)
        db.commit()
    except (AppError, SQLAlchemyError):
        db.rollback()
        logger.warning(
            "Post-commit attachment byte deletion deferred to the worker",
            extra={"event": "patient_file.deletion_deferred", "job_id": str(job_id)},
        )


@deletion_router.get("", response_model=Page[PatientFileDeletionPublic])
def list_patient_file_deletions(  # require_admin guard, unread  # pylint: disable=unused-argument
    state: PatientFileDeletionState | None = None,
    pagination: PaginationParams = Depends(pagination_params),
    current_user: User = Depends(require_admin),
    patient_file_service: PatientFileService = Depends(get_patient_file_service),
) -> Page[PatientFileDeletionPublic]:
    """Operator view of physical-deletion jobs. Jobs are never deleted."""
    items, total = patient_file_service.list_deletions(
        limit=pagination.limit, offset=pagination.offset, state=state
    )
    return Page(
        items=[PatientFileDeletionPublic.model_validate(item) for item in items],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@deletion_router.post("/{job_id}/retry")
def retry_patient_file_deletion(
    job_id: uuid.UUID,
    current_user: User = Depends(require_admin),
    patient_file_service: PatientFileService = Depends(get_patient_file_service),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
) -> JSONResponse:
    """Re-run byte deletion for a pending or blocked job, with the reference check."""

    def _operation() -> tuple[int, dict[str, Any]]:
        job = patient_file_service.retry_deletion(job_id, current_user=current_user)
        return status.HTTP_200_OK, PatientFileDeletionPublic.model_validate(job).model_dump(
            mode="json"
        )

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint=f"POST /api/v1/patient-file-deletions/{job_id}/retry",
        payload={"job_id": str(job_id)},
        operation=_operation,
        authorize=lambda: require_admin(current_user),
    )


def _hash_upload(file: UploadFile, *, max_bytes: int) -> tuple[str, int]:
    """Hash an upload's bytes once, enforcing the size ceiling on the way.

    Used to build a content-addressed idempotency fingerprint. The stream is
    rewound afterwards so the storage layer reads it from the start; this is
    cheap because ``UploadFile`` is a spooled temporary file, never a socket.
    """

    digest = hashlib.sha256()
    size_bytes = 0
    for chunk in iter_file_chunks(file.file):
        size_bytes += len(chunk)
        if size_bytes > max_bytes:
            raise PatientFileTooLargeError()
        digest.update(chunk)
    file.file.seek(0)
    return digest.hexdigest(), size_bytes


def _content_disposition(filename: str) -> str:
    """Build a download header that survives non-ASCII and quote characters.

    ``filename`` is the fallback for old clients and must be pure ASCII with
    quotes neutralized; ``filename*`` carries the real UTF-8 name (RFC 5987).
    The name is display metadata only — it never influences a path.
    """

    ascii_name = filename.encode("ascii", "ignore").decode("ascii").replace('"', "'").strip()
    fallback = f'attachment; filename="{ascii_name or "download"}"'
    return f"{fallback}; filename*=UTF-8''{quote(filename)}"
