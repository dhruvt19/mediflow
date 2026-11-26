"""Post-commit physical deletion of attachment bytes (Stage 3, finding A10).

A job exists only if the request that deleted the catalogue row and wrote the
audit event committed. Processing a job:

1. claims it with ``SELECT ... FOR UPDATE SKIP LOCKED`` (one processor at a time);
2. re-checks that no surviving ``patient_files`` row references the object,
   and refuses (``blocked``) if one does;
3. deletes the bytes, where a missing object already counts as deleted;
4. marks the job ``completed``.

The caller commits. A crash at any point leaves the job ``pending`` and the
next run converges: deleting an absent object is a no-op. See
``docs/stage-3/ATTACHMENT_STORAGE_PROTOCOL.md``.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.exceptions import FileStorageError
from app.core.logging import get_logger
from app.models.enums import PatientFileDeletionState as State
from app.models.patient_file_deletion import PatientFileDeletion
from app.repositories.patient_file_deletion_repository import PatientFileDeletionRepository
from app.services.file_storage import FileStorage

logger = get_logger(__name__)

PROCESSABLE = (State.PENDING,)
RETRYABLE = (State.PENDING, State.BLOCKED)


def _utc_now() -> datetime:
    return datetime.now(UTC)


class PatientFileDeletionProcessor:
    def __init__(
        self,
        session: Session,
        storage: FileStorage,
        *,
        clock: Callable[[], datetime] = _utc_now,
        jobs: PatientFileDeletionRepository | None = None,
    ) -> None:
        self._jobs = jobs or PatientFileDeletionRepository(session)
        self._storage = storage
        self._clock = clock

    def process(
        self, job_id: uuid.UUID, *, states: tuple[State, ...] = PROCESSABLE
    ) -> PatientFileDeletion | None:
        """Attempt one job; returns it (flushed, not committed) or ``None`` if not claimable."""
        job = self._jobs.claim(job_id, states=states)
        if job is None:
            return None
        now = self._clock()
        job.attempts += 1
        job.last_attempt_at = now
        if self._jobs.object_is_referenced(job.stored_filename):
            # Never delete bytes a surviving row still describes.
            job.state = State.BLOCKED
            job.last_error = "object_still_referenced"
            logger.warning(
                "Attachment byte deletion refused: object still referenced",
                extra={"event": "patient_file.deletion_blocked", "job_id": str(job.id)},
            )
            return job
        try:
            self._storage.delete(job.stored_filename)
        except FileStorageError:
            job.state = State.PENDING
            job.last_error = "storage_delete_failed"
            logger.warning(
                "Attachment byte deletion failed; will retry",
                extra={"event": "patient_file.deletion_failed", "job_id": str(job.id)},
            )
            return job
        job.state = State.COMPLETED
        job.last_error = None
        job.completed_at = now
        return job
