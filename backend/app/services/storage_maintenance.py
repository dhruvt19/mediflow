"""Attachment storage recovery: deletion worker and reconciliation (Stage 3, A10).

* :func:`process_pending_deletions` finishes committed deletion jobs that the
  request could not complete (crash, storage error). Each job is processed in
  its own transaction.
* :func:`reconcile` compares the store with the catalogue. It reclaims only
  objects that no row and no unfinished job accounts for *and* that are older
  than the retention period, re-checking each one immediately before deleting
  it. Rows whose bytes are missing or altered are reported, never "repaired":
  they are evidence of an earlier fault. The default is a dry run.

See ``docs/stage-3/ATTACHMENT_STORAGE_PROTOCOL.md``.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.exceptions import FileStorageError
from app.models.patient_file import PatientFile
from app.repositories.patient_file_deletion_repository import PatientFileDeletionRepository
from app.services.file_storage import FileStorage
from app.services.patient_file_deletion_processor import PatientFileDeletionProcessor

DEFAULT_RETENTION = timedelta(hours=24)
_BATCH = 500


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class CatalogueEntry:
    file_id: str
    stored_filename: str
    size_bytes: int
    sha256: str


class Catalogue(Protocol):
    """What reconciliation needs from the database."""

    def protected_names(self, names: list[str]) -> set[str]: ...

    def entries(self) -> Iterator[CatalogueEntry]: ...


class SqlCatalogue:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._jobs = PatientFileDeletionRepository(session)

    def protected_names(self, names: list[str]) -> set[str]:
        return self._jobs.protected_names(names)

    def entries(self) -> Iterator[CatalogueEntry]:
        rows = self._session.execute(
            select(
                PatientFile.id,
                PatientFile.stored_filename,
                PatientFile.size_bytes,
                PatientFile.sha256,
            ).execution_options(yield_per=_BATCH)
        )
        for file_id, stored_filename, size_bytes, sha256 in rows:
            yield CatalogueEntry(str(file_id), stored_filename, size_bytes, sha256)


@dataclass
class ReconciliationReport:
    applied: bool
    retention_hours: float
    objects_scanned: int = 0
    orphans: list[str] = field(default_factory=list)
    orphans_deleted: list[str] = field(default_factory=list)
    stale_incomplete: list[str] = field(default_factory=list)
    incomplete_deleted: list[str] = field(default_factory=list)
    missing_objects: list[str] = field(default_factory=list)
    integrity_mismatches: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, object]:
        return {
            "applied": self.applied,
            "retention_hours": self.retention_hours,
            "objects_scanned": self.objects_scanned,
            "orphans": len(self.orphans),
            "orphans_deleted": len(self.orphans_deleted),
            "stale_incomplete": len(self.stale_incomplete),
            "incomplete_deleted": len(self.incomplete_deleted),
            # File ids only: the catalogue ids are the actionable evidence.
            "missing_objects": self.missing_objects,
            "integrity_mismatches": self.integrity_mismatches,
        }


def _chunks(items: list[str], size: int) -> Iterator[list[str]]:
    for start in range(0, len(items), size):
        yield items[start : start + size]


def reconcile(
    catalogue: Catalogue,
    storage: FileStorage,
    *,
    retention: timedelta = DEFAULT_RETENTION,
    apply: bool = False,
    verify_checksums: bool = False,
    now: Callable[[], datetime] = _utc_now,
) -> ReconciliationReport:
    if retention < timedelta(0):
        raise ValueError("retention must not be negative")
    cutoff = now() - retention
    report = ReconciliationReport(applied=apply, retention_hours=retention.total_seconds() / 3600)

    objects = list(storage.iter_objects())
    report.objects_scanned = len(objects)
    aged = [item.name for item in objects if item.modified_at <= cutoff]
    protected: set[str] = set()
    for batch in _chunks(aged, _BATCH):
        protected |= catalogue.protected_names(batch)
    report.orphans = sorted(name for name in aged if name not in protected)
    if apply:
        for name in report.orphans:
            # Re-check right before deleting: the catalogue is the authority.
            if catalogue.protected_names([name]):
                continue
            storage.delete(name)
            report.orphans_deleted.append(name)

    report.stale_incomplete = sorted(
        item.name for item in storage.iter_incomplete() if item.modified_at <= cutoff
    )
    if apply:
        for name in report.stale_incomplete:
            storage.delete_incomplete(name)
            report.incomplete_deleted.append(name)

    for entry in catalogue.entries():
        if not storage.exists(entry.stored_filename):
            report.missing_objects.append(entry.file_id)
            continue
        if verify_checksums:
            try:
                size_bytes, sha256 = storage.measure(entry.stored_filename)
            except FileStorageError:
                report.missing_objects.append(entry.file_id)
                continue
            if (size_bytes, sha256) != (entry.size_bytes, entry.sha256):
                report.integrity_mismatches.append(entry.file_id)
    return report


@dataclass
class DeletionRunReport:
    attempted: int = 0
    completed: int = 0
    blocked: int = 0
    still_pending: int = 0

    def as_dict(self) -> dict[str, int]:
        return {
            "attempted": self.attempted,
            "completed": self.completed,
            "blocked": self.blocked,
            "still_pending": self.still_pending,
        }


def process_pending_deletions(
    session_factory: sessionmaker[Session], storage: FileStorage, *, limit: int = 100
) -> DeletionRunReport:
    report = DeletionRunReport()
    with session_factory() as session:
        job_ids = PatientFileDeletionRepository(session).pending_ids(limit=limit)
    for job_id in job_ids:
        with session_factory() as session:
            job = PatientFileDeletionProcessor(session, storage).process(job_id)
            if job is None:  # completed or claimed by another worker meanwhile
                continue
            state = job.state.value
            session.commit()
        report.attempted += 1
        if state == "completed":
            report.completed += 1
        elif state == "blocked":
            report.blocked += 1
        else:
            report.still_pending += 1
    return report
