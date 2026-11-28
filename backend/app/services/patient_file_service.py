"""Patient file attachment business logic.

Owns the *catalogue row and the stored bytes together*. A row is written only
after its bytes are durable, and a failed write removes the just-stored object
before re-raising, so the two can never be left describing different things.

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

from sqlalchemy import event
from sqlalchemy.orm import Session

from app.core.access_audit import note_access_denied
from app.core.exceptions import (
    FileStorageError,
    PatientFileNotFoundError,
    UnsupportedFileTypeError,
)
from app.core.logging import get_logger
from app.models.enums import AuditAction, PatientFileCategory
from app.models.patient_file import PatientFile
from app.models.user import User
from app.repositories.patient_file_repository import PatientFileRepository
from app.schemas.patient_file import PatientFileUploadMeta
from app.services.audit_service import AuditService
from app.services.file_signatures import HEAD_BYTES, content_matches_type
from app.services.file_storage import FileStorage
from app.services.patient_access import PatientAccessService
from app.services.reference_validation import ReferenceValidator

logger = get_logger(__name__)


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
    ) -> PatientFile:
        self._access.require_read(patient_id, current_user=current_user)
        self._validate_content_type(content_type)
        self._references.require_encounter_for_patient(
            meta.encounter_id, patient_id=patient_id, linked_by=current_user
        )

        if not stream.seekable():
            # The signature check below must read the head and rewind.
            raise UnsupportedFileTypeError("The upload could not be verified.")
        # Rewind so the whole object is stored regardless of how much of the
        # stream the caller already consumed while parsing the form.
        stream.seek(0)
        if not content_matches_type(stream.read(HEAD_BYTES), content_type):
            # AUD-018: e.g. a Windows executable declared as application/pdf.
            raise UnsupportedFileTypeError(
                "The file's contents do not match its declared type, so it cannot be attached."
            )
        stream.seek(0)

        stored = self._storage.store(
            stream, filename=meta.original_filename, max_bytes=self._max_size_bytes
        )
        # If the transaction never commits, the stored bytes must not outlive it.
        self._blob_hooks().on_rollback(stored.stored_filename)
        try:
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
        except Exception:
            # Compensating action: a row that never landed must not leave an
            # orphaned object behind. The row write is flushed, not committed,
            # so a later rollback is the caller's concern — but bytes outside
            # the database are not rolled back for us.
            self._storage.delete(stored.stored_filename)
            raise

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

    def delete_file(self, file_id: uuid.UUID, *, current_user: User) -> None:
        """Remove a file's row and, once that removal commits, its bytes.

        The bytes used to go first, before the transaction committed: a commit
        that then failed left a row pointing at nothing (AUD-018). Now the row
        delete commits first and the bytes are removed after the commit; a
        rollback keeps both. A failed post-commit byte delete leaves only an
        unreferenced object (logged), never a dangling row.

        The identifiers the audit event needs are captured before the row is
        removed — a deleted ORM instance is expired, and reading it afterwards
        would raise instead of reporting what was deleted.
        """

        patient_file = self._get_visible(file_id, current_user=current_user)
        patient_file_id = patient_file.id
        patient_id = patient_file.patient_id

        self._blob_hooks().on_commit(patient_file.stored_filename)
        self._files.delete(patient_file)

        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.PATIENT_FILE_DELETED.value,
            entity_type="patient_file",
            entity_id=patient_file_id,
            metadata={"patient_id": str(patient_id)},
        )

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
        if patient_file is None:
            raise PatientFileNotFoundError()
        if not self._access.may_read(patient_file.patient_id, current_user=current_user):
            # Same shape as "does not exist": never confirm that an
            # unauthorized id names a real file. Audited (AUD-007).
            note_access_denied(
                actor_id=current_user.id,
                action=AuditAction.PATIENT_FILE_ACCESS_DENIED,
                entity_type="patient_file",
                entity_id=patient_file.id,
            )
            raise PatientFileNotFoundError()
        return patient_file

    def _blob_hooks(self) -> _BlobTransactionHooks:
        hooks = self._session.info.get(_BLOB_HOOKS_KEY)
        if hooks is None:
            hooks = _BlobTransactionHooks(self._session, self._storage)
            self._session.info[_BLOB_HOOKS_KEY] = hooks
        return hooks

    def _validate_content_type(self, content_type: str) -> None:
        normalized = (content_type or "").split(";")[0].strip().lower()
        if normalized not in self._allowed_content_types:
            raise UnsupportedFileTypeError()


_BLOB_HOOKS_KEY = "mediflow.patient_file_blob_hooks"


class _BlobTransactionHooks:
    """Tie stored bytes to the fate of the session's transaction (AUD-018).

    * ``on_commit``: bytes to remove only once the row delete has committed.
    * ``on_rollback``: bytes just stored that must go if the row never commits.
    """

    def __init__(self, session: Session, storage: FileStorage) -> None:
        self._storage = storage
        self._delete_on_commit: list[str] = []
        self._delete_on_rollback: list[str] = []
        event.listen(session, "after_commit", self._after_commit)
        event.listen(session, "after_rollback", self._after_rollback)

    def on_commit(self, stored_filename: str) -> None:
        self._delete_on_commit.append(stored_filename)

    def on_rollback(self, stored_filename: str) -> None:
        self._delete_on_rollback.append(stored_filename)

    def _after_commit(self, _session: Session) -> None:
        names, self._delete_on_commit = self._delete_on_commit, []
        self._delete_on_rollback = []
        self._remove(names)

    def _after_rollback(self, _session: Session) -> None:
        names, self._delete_on_rollback = self._delete_on_rollback, []
        self._delete_on_commit = []
        self._remove(names)

    def _remove(self, names: list[str]) -> None:
        for name in names:
            try:
                self._storage.delete(name)
            # The transaction outcome is already final; a storage failure here may
            # only leave an unreferenced object, so it is logged, never raised.
            except Exception:  # noqa: BLE001  # pylint: disable=broad-exception-caught
                logger.warning("patient file bytes could not be removed (object kept)")


def _trimmed(value: str | None) -> str | None:
    """Normalize an optional free-text field: trimmed, and ``None`` when empty."""

    if value is None:
        return None
    stripped = value.strip()
    return stripped or None
