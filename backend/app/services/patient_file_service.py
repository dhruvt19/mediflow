"""Patient file attachment business logic.

Owns the *catalogue row and the stored bytes together* (Stage 3, finding A10;
see ``docs/stage-3/ATTACHMENT_STORAGE_PROTOCOL.md``):

* **Upload.** Bytes are durable (temporary object, measured size and SHA-256,
  atomic rename) before the row can commit. Any failure inside the request
  removes the just-stored object, because the transaction cannot commit. A
  failure of the commit itself is ambiguous, so bytes are never removed after
  it is attempted; reconciliation reclaims a truly unreferenced object.
* **Delete.** The row deletion, a ``patient_file_deletions`` job and the audit
  event commit together. Bytes are removed only afterwards, by processing that
  committed job, so a failed request can never destroy bytes a surviving row
  still describes.

Safety rules enforced here:

* the content type must be on the configured allow-list;
* the size ceiling is enforced by the storage layer *while* the stream is
  consumed, so a rejected upload never lands on disk;
* the filename the client supplies is display metadata only — it is never used
  to build a path (see ``app.services.file_storage``);
* an attachment may only be filed under the patient named in the request, and
  only under an encounter that belongs to that same patient.

The bytes themselves are opaque: they are never parsed, never scanned for
meaning, and never used as a source of clinical facts.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection, Iterator
from typing import BinaryIO

from sqlalchemy.orm import Session

from app.core.exceptions import (
    FileStorageError,
    PatientFileDeletionNotFoundError,
    PatientFileNotFoundError,
    UnsupportedFileTypeError,
)
from app.models.enums import AuditAction, PatientFileCategory, PatientFileDeletionState
from app.models.patient_file import PatientFile
from app.models.patient_file_deletion import PatientFileDeletion
from app.models.user import User
from app.repositories.patient_file_deletion_repository import PatientFileDeletionRepository
from app.repositories.patient_file_repository import PatientFileRepository
from app.schemas.patient_file import PatientFileUploadMeta
from app.services.audit_service import AuditService
from app.services.file_storage import FileStorage
from app.services.patient_access import PatientAccessService
from app.services.patient_file_deletion_processor import (
    RETRYABLE,
    PatientFileDeletionProcessor,
)
from app.services.reference_validation import ReferenceValidator


class PatientFileService:
    """Use cases for attaching, listing, downloading and removing patient files."""

    def authorize_patient(self, patient_id: uuid.UUID, *, current_user: User) -> None:
        """Check patient visibility without generating, mutating, or auditing."""
        self._access.require_read(patient_id, current_user=current_user)

    def __init__(
        self,
        session: Session,
        storage: FileStorage,
        *,
        max_size_bytes: int,
        allowed_content_types: Collection[str],
    ) -> None:
        self._session = session
        self._files = PatientFileRepository(session)
        self._deletions = PatientFileDeletionRepository(session)
        self._processor = PatientFileDeletionProcessor(session, storage)
        self._references = ReferenceValidator(session)
        self._access = PatientAccessService(session)
        self._audit = AuditService(session)
        self._storage = storage
        self._max_size_bytes = max_size_bytes
        self._allowed_content_types = {item.strip().lower() for item in allowed_content_types}

    @property
    def max_size_bytes(self) -> int:
        """Configured upload ceiling.

        Exposed because the API layer must enforce the same bound while it
        hashes an upload for the idempotency fingerprint, and the two must not
        be able to disagree about what "too large" means.
        """

        return self._max_size_bytes

    def upload_file(
        self,
        patient_id: uuid.UUID,
        *,
        meta: PatientFileUploadMeta,
        content_type: str,
        stream: BinaryIO,
        current_user: User,
        expected_sha256: str | None = None,
        expected_size_bytes: int | None = None,
    ) -> PatientFile:
        self._access.require_read(patient_id, current_user=current_user)
        self._validate_content_type(content_type)
        self._references.require_encounter_for_patient(meta.encounter_id, patient_id=patient_id)

        if stream.seekable():
            # Rewind so the whole object is stored regardless of how much of
            # the stream the caller already consumed while parsing the form.
            stream.seek(0)

        stored = self._storage.store(
            stream, filename=meta.original_filename, max_bytes=self._max_size_bytes
        )
        try:
            if (expected_sha256 is not None and stored.sha256 != expected_sha256) or (
                expected_size_bytes is not None and stored.size_bytes != expected_size_bytes
            ):
                # The stream changed between fingerprinting and storage.
                raise FileStorageError()
            patient_file = self._files.create(
                patient_id=patient_id,
                encounter_id=meta.encounter_id,
                category=meta.category,
                original_filename=meta.original_filename.strip(),
                stored_filename=stored.stored_filename,
                content_type=content_type.strip().lower(),
                size_bytes=stored.size_bytes,
                sha256=stored.sha256,
                description=_trimmed(meta.description),
                uploaded_by_id=current_user.id,
            )
            self._audit.record(
                actor_id=current_user.id,
                action=AuditAction.PATIENT_FILE_UPLOADED.value,
                entity_type="patient_file",
                entity_id=patient_file.id,
                metadata={
                    "patient_id": str(patient_id),
                    "category": patient_file.category.value,
                    "size_bytes": patient_file.size_bytes,
                    "sha256": patient_file.sha256,
                },
            )
        except BaseException:
            # Compensation: the request transaction cannot commit once this
            # method raises, so no row can ever describe this object. (A failed
            # *commit* is ambiguous and is left to reconciliation instead.)
            self._storage.delete(stored.stored_filename)
            raise
        return patient_file

    def get_file(self, file_id: uuid.UUID, *, current_user: User) -> PatientFile:
        return self._get_visible(file_id, current_user=current_user)

    def open_content(
        self, file_id: uuid.UUID, *, current_user: User
    ) -> tuple[PatientFile, Iterator[bytes]]:
        """Return the catalog row and a lazy stream over its bytes.

        The row is authorized and the object's presence confirmed *before* the
        response starts, so a missing object is a clean 500 rather than a
        download that breaks halfway through.
        """

        patient_file = self._get_visible(file_id, current_user=current_user)
        if not self._storage.exists(patient_file.stored_filename):
            raise FileStorageError()
        return patient_file, self._storage.iter_chunks(patient_file.stored_filename)

    def delete_file(self, file_id: uuid.UUID, *, current_user: User) -> uuid.UUID:
        """Remove a file's row and record a physical-deletion job; return the job id.

        The bytes are *not* touched here. The row deletion, the job and the
        audit event share the caller's transaction; the bytes are removed by
        :meth:`process_deletion` only after that transaction has committed.

        The identifiers the job and audit event need are captured before the
        row is removed: a deleted ORM instance is expired.
        """

        patient_file = self._get_visible(file_id, current_user=current_user)
        patient_file_id = patient_file.id
        patient_id = patient_file.patient_id
        stored_filename = patient_file.stored_filename
        size_bytes = patient_file.size_bytes
        sha256 = patient_file.sha256

        self._files.delete(patient_file)
        job = self._deletions.enqueue(
            patient_file_id=patient_file_id,
            patient_id=patient_id,
            stored_filename=stored_filename,
            size_bytes=size_bytes,
            sha256=sha256,
            requested_by_id=current_user.id,
        )
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.PATIENT_FILE_DELETED.value,
            entity_type="patient_file",
            entity_id=patient_file_id,
            metadata={"patient_id": str(patient_id), "deletion_job_id": str(job.id)},
        )
        return job.id

    def process_deletion(self, job_id: uuid.UUID) -> PatientFileDeletion | None:
        """Remove the bytes of a *committed* deletion job; the caller commits."""
        return self._processor.process(job_id)

    def retry_deletion(self, job_id: uuid.UUID, *, current_user: User) -> PatientFileDeletion:
        """Operator retry of a pending or blocked job, with the same reference check."""
        job = self._deletions.get(job_id)
        if job is None:
            raise PatientFileDeletionNotFoundError()
        previous_state = job.state
        processed = self._processor.process(job_id, states=RETRYABLE)
        current = processed or job
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.PATIENT_FILE_DELETION_RETRIED.value,
            entity_type="patient_file_deletion",
            entity_id=current.id,
            metadata={
                "patient_id": str(current.patient_id),
                "previous_state": previous_state.value,
                "state": current.state.value,
            },
        )
        return current

    def list_deletions(
        self, *, limit: int, offset: int, state: PatientFileDeletionState | None = None
    ) -> tuple[list[PatientFileDeletion], int]:
        return self._deletions.list_paginated(limit=limit, offset=offset, state=state)

    def list_files(
        self,
        *,
        patient_id: uuid.UUID,
        limit: int,
        offset: int,
        current_user: User,
        category: PatientFileCategory | None = None,
    ) -> tuple[list[PatientFile], int]:
        self._access.require_read(patient_id, current_user=current_user)
        return self._files.list_paginated(
            limit=limit, offset=offset, patient_id=patient_id, category=category
        )

    def _get_visible(self, file_id: uuid.UUID, *, current_user: User) -> PatientFile:
        patient_file = self._files.get_by_id(file_id)
        if patient_file is None or not self._access.may_read(
            patient_file.patient_id, current_user=current_user
        ):
            # Same shape as "does not exist": never confirm that an
            # unauthorized id names a real file.
            raise PatientFileNotFoundError()
        return patient_file

    def _validate_content_type(self, content_type: str) -> None:
        normalized = (content_type or "").split(";")[0].strip().lower()
        if normalized not in self._allowed_content_types:
            raise UnsupportedFileTypeError()


def _trimmed(value: str | None) -> str | None:
    """Normalize an optional free-text field: trimmed, and ``None`` when empty."""

    if value is None:
        return None
    stripped = value.strip()
    return stripped or None
