"""Stage 3 S03.05/S03.06: attachment deletion jobs, upload compensation, reconciliation.

Provider-free: real ``LocalFileStorage`` in a temporary directory, the real
service and processor, and small in-memory stand-ins for the repositories.
Database-backed behaviour (row locks, commit/rollback, endpoints) is covered
by the guarded real-store suite in ``phase12_e2e/test_stage3_integrity.py``.
"""

from __future__ import annotations

import io
import os
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.core.exceptions import FileStorageError, PatientFileDeletionNotFoundError
from app.models.enums import PatientFileDeletionState as State
from app.services.file_storage import LocalFileStorage
from app.services.patient_file_deletion_processor import PatientFileDeletionProcessor
from app.services.patient_file_service import PatientFileService
from app.services.storage_maintenance import CatalogueEntry, reconcile


class _Jobs:
    """In-memory deletion-job repository with the processor's contract."""

    def __init__(self) -> None:
        self.jobs: dict[uuid.UUID, SimpleNamespace] = {}
        self.referenced: set[str] = set()
        self.locked: set[uuid.UUID] = set()

    def enqueue(self, **values: object) -> SimpleNamespace:
        job = SimpleNamespace(
            id=uuid.uuid4(),
            state=State.PENDING,
            attempts=0,
            last_error=None,
            last_attempt_at=None,
            completed_at=None,
            **values,
        )
        self.jobs[job.id] = job
        return job

    def get(self, job_id: uuid.UUID) -> SimpleNamespace | None:
        return self.jobs.get(job_id)

    def claim(self, job_id: uuid.UUID, *, states: tuple[State, ...]) -> SimpleNamespace | None:
        job = self.jobs.get(job_id)
        if job is None or job.state not in states or job_id in self.locked:
            return None
        return job

    def object_is_referenced(self, stored_filename: str) -> bool:
        return stored_filename in self.referenced

    def list_paginated(self, **_kwargs: object) -> tuple[list[SimpleNamespace], int]:
        return list(self.jobs.values()), len(self.jobs)


class _Rows:
    def __init__(self) -> None:
        self.rows: dict[uuid.UUID, SimpleNamespace] = {}
        self.fail_create = False

    def get_by_id(self, file_id: uuid.UUID) -> SimpleNamespace | None:
        return self.rows.get(file_id)

    def create(self, **values: object) -> SimpleNamespace:
        if self.fail_create:
            raise RuntimeError("row creation failed")
        row = SimpleNamespace(id=uuid.uuid4(), **values)
        self.rows[row.id] = row
        return row

    def delete(self, row: SimpleNamespace) -> None:
        self.rows.pop(row.id, None)


class _Audit:
    def __init__(self) -> None:
        self.fail = False
        self.events: list[dict[str, object]] = []

    def record(self, **event: object) -> None:
        if self.fail:
            raise RuntimeError("audit write failed")
        self.events.append(event)


class Stack:
    def __init__(self, root: Path) -> None:
        self.storage = LocalFileStorage(root)
        self.storage.ensure_root()
        self.rows = _Rows()
        self.jobs = _Jobs()
        self.audit = _Audit()
        self.user = SimpleNamespace(id=uuid.uuid4())
        self.patient_id = uuid.uuid4()
        service = PatientFileService.__new__(PatientFileService)
        service._storage = self.storage  # noqa: SLF001
        service._files = self.rows  # noqa: SLF001
        service._deletions = self.jobs  # noqa: SLF001
        service._processor = PatientFileDeletionProcessor(  # noqa: SLF001
            None,  # type: ignore[arg-type]
            self.storage,
            jobs=self.jobs,  # type: ignore[arg-type]
        )
        service._audit = self.audit  # noqa: SLF001
        service._access = SimpleNamespace(  # noqa: SLF001
            require_read=lambda *_a, **_k: None, may_read=lambda *_a, **_k: True
        )
        service._references = SimpleNamespace(  # noqa: SLF001
            require_encounter_for_patient=lambda *_a, **_k: None
        )
        service._allowed_content_types = {"application/pdf"}  # noqa: SLF001
        service._max_size_bytes = 1024  # noqa: SLF001
        self.service = service

    def upload(self, data: bytes = b"%PDF-1.7 synthetic", **expected: object) -> SimpleNamespace:
        return self.service.upload_file(  # type: ignore[return-value]
            self.patient_id,
            meta=SimpleNamespace(
                category=SimpleNamespace(value="lab_result"),
                encounter_id=None,
                description=None,
                original_filename="report.pdf",
            ),
            content_type="application/pdf",
            stream=io.BytesIO(data),
            current_user=self.user,
            **expected,
        )

    def stored_names(self) -> set[str]:
        return {item.name for item in self.storage.iter_objects()}


@pytest.fixture
def stack(tmp_path: Path) -> Stack:
    return Stack(tmp_path / "files")


# --- upload (S03.06) -----------------------------------------------------------


def test_successful_upload_keeps_measured_object(stack: Stack) -> None:
    row = stack.upload()
    assert stack.stored_names() == {row.stored_filename}
    assert stack.storage.measure(row.stored_filename) == (row.size_bytes, row.sha256)


@pytest.mark.parametrize("failure", ["row", "audit"])
def test_failed_upload_leaves_no_object(stack: Stack, failure: str) -> None:
    if failure == "row":
        stack.rows.fail_create = True
    else:
        stack.audit.fail = True
    with pytest.raises(RuntimeError):
        stack.upload()
    assert stack.stored_names() == set()
    assert list(stack.storage.iter_incomplete()) == []


@pytest.mark.parametrize("field", ["expected_sha256", "expected_size_bytes"])
def test_upload_whose_bytes_changed_after_fingerprinting_is_rejected(
    stack: Stack, field: str
) -> None:
    wrong: object = "0" * 64 if field == "expected_sha256" else 1
    with pytest.raises(FileStorageError):
        stack.upload(**{field: wrong})
    assert stack.stored_names() == set()
    assert stack.rows.rows == {}


# --- delete (S03.05) -----------------------------------------------------------


def test_delete_records_job_and_audit_without_touching_bytes(stack: Stack) -> None:
    row = stack.upload()
    job_id = stack.service.delete_file(row.id, current_user=stack.user)

    job = stack.jobs.get(job_id)
    assert job is not None and job.state is State.PENDING
    assert (job.stored_filename, job.size_bytes, job.sha256) == (
        row.stored_filename,
        row.size_bytes,
        row.sha256,
    )
    assert job.requested_by_id == stack.user.id
    assert stack.audit.events[-1]["metadata"]["deletion_job_id"] == str(job_id)
    assert row.stored_filename in stack.stored_names()  # not yet: only after commit


def test_processing_committed_job_removes_bytes_once(stack: Stack) -> None:
    row = stack.upload()
    job_id = stack.service.delete_file(row.id, current_user=stack.user)

    job = stack.service.process_deletion(job_id)
    assert job is not None and job.state is State.COMPLETED and job.attempts == 1
    assert stack.stored_names() == set()
    # Duplicate delivery converges: a completed job is not claimable again.
    assert stack.service.process_deletion(job_id) is None
    assert job.attempts == 1


def test_job_claimed_by_another_worker_is_skipped(stack: Stack) -> None:
    row = stack.upload()
    job_id = stack.service.delete_file(row.id, current_user=stack.user)
    stack.jobs.locked.add(job_id)
    assert stack.service.process_deletion(job_id) is None
    assert row.stored_filename in stack.stored_names()


def test_bytes_still_referenced_by_a_row_are_never_deleted(stack: Stack) -> None:
    row = stack.upload()
    job_id = stack.service.delete_file(row.id, current_user=stack.user)
    stack.jobs.referenced.add(row.stored_filename)  # e.g. a surviving row

    job = stack.service.process_deletion(job_id)
    assert job is not None and job.state is State.BLOCKED
    assert job.last_error == "object_still_referenced"
    assert row.stored_filename in stack.stored_names()

    # An operator retry re-checks; once nothing references it, it completes.
    stack.jobs.referenced.clear()
    retried = stack.service.retry_deletion(job_id, current_user=stack.user)
    assert retried.state is State.COMPLETED
    assert stack.stored_names() == set()
    assert stack.audit.events[-1]["metadata"]["previous_state"] == "blocked"


def test_storage_failure_keeps_job_pending_with_evidence(
    stack: Stack, monkeypatch: pytest.MonkeyPatch
) -> None:
    row = stack.upload()
    job_id = stack.service.delete_file(row.id, current_user=stack.user)

    def broken(_name: str) -> None:
        raise FileStorageError()

    monkeypatch.setattr(stack.storage, "delete", broken)
    job = stack.service.process_deletion(job_id)
    assert job is not None and job.state is State.PENDING
    assert (job.attempts, job.last_error) == (1, "storage_delete_failed")

    monkeypatch.undo()
    job = stack.service.process_deletion(job_id)
    assert job is not None and job.state is State.COMPLETED and job.attempts == 2


def test_crash_after_bytes_removed_before_completion_converges(stack: Stack) -> None:
    row = stack.upload()
    job_id = stack.service.delete_file(row.id, current_user=stack.user)
    stack.storage.delete(row.stored_filename)  # bytes gone, job not marked complete

    job = stack.service.process_deletion(job_id)
    assert job is not None and job.state is State.COMPLETED


def test_retry_of_unknown_job_is_not_found(stack: Stack) -> None:
    with pytest.raises(PatientFileDeletionNotFoundError):
        stack.service.retry_deletion(uuid.uuid4(), current_user=stack.user)


# --- storage listing and reconciliation ----------------------------------------


class _Catalogue:
    def __init__(self) -> None:
        self.rows: list[CatalogueEntry] = []
        self.jobs: set[str] = set()
        self.protect_on_recheck: set[str] = set()

    def protected_names(self, names: list[str]) -> set[str]:
        rows = {entry.stored_filename for entry in self.rows}
        protected = (rows | self.jobs) & set(names)
        if len(names) == 1:
            protected |= self.protect_on_recheck & set(names)
        return protected

    def entries(self):  # noqa: ANN201
        yield from self.rows


def _age(storage: LocalFileStorage, name: str, *, hours: float, incomplete: bool = False) -> None:
    base = storage.root / "incomplete" if incomplete else storage.root / name[:2]
    stamp = time.time() - hours * 3600
    os.utime(base / name, (stamp, stamp))


def test_reconcile_reclaims_only_old_unaccounted_objects(stack: Stack) -> None:
    kept = stack.upload(b"row bytes")
    orphan = stack.storage.store(io.BytesIO(b"orphan"), filename="x.pdf", max_bytes=1024)
    young = stack.storage.store(io.BytesIO(b"young"), filename="x.pdf", max_bytes=1024)
    pending = stack.storage.store(io.BytesIO(b"pending"), filename="x.pdf", max_bytes=1024)
    raced = stack.storage.store(io.BytesIO(b"raced"), filename="x.pdf", max_bytes=1024)
    for name in (
        kept.stored_filename,
        orphan.stored_filename,
        pending.stored_filename,
        raced.stored_filename,
    ):
        _age(stack.storage, name, hours=48)
    stale_part = stack.storage.root / "incomplete" / "abc.part"
    stale_part.write_bytes(b"partial")
    _age(stack.storage, "abc.part", hours=48, incomplete=True)

    catalogue = _Catalogue()
    catalogue.rows.append(
        CatalogueEntry(str(kept.id), kept.stored_filename, kept.size_bytes, kept.sha256)
    )
    catalogue.jobs.add(pending.stored_filename)
    catalogue.protect_on_recheck.add(raced.stored_filename)  # a row appears meanwhile

    dry = reconcile(catalogue, stack.storage)
    assert set(dry.orphans) == {orphan.stored_filename, raced.stored_filename}
    assert dry.orphans_deleted == [] and dry.stale_incomplete == ["abc.part"]
    assert young.stored_filename in stack.stored_names()

    applied = reconcile(catalogue, stack.storage, apply=True)
    assert applied.orphans_deleted == [orphan.stored_filename]
    assert applied.incomplete_deleted == ["abc.part"]
    assert stack.stored_names() == {
        kept.stored_filename,
        young.stored_filename,
        pending.stored_filename,
        raced.stored_filename,
    }


def test_reconcile_reports_missing_and_altered_bytes_without_repair(stack: Stack) -> None:
    intact = stack.upload(b"intact")
    altered = stack.upload(b"original")
    missing = stack.upload(b"will vanish")
    (stack.storage.root / altered.stored_filename[:2] / altered.stored_filename).write_bytes(
        b"tampered"
    )
    stack.storage.delete(missing.stored_filename)
    catalogue = _Catalogue()
    catalogue.rows = [
        CatalogueEntry(str(row.id), row.stored_filename, row.size_bytes, row.sha256)
        for row in (intact, altered, missing)
    ]

    report = reconcile(catalogue, stack.storage, apply=True, verify_checksums=True)
    assert report.missing_objects == [str(missing.id)]
    assert report.integrity_mismatches == [str(altered.id)]
    assert report.orphans_deleted == []
    assert altered.stored_filename in stack.stored_names()


def test_reconcile_rejects_negative_retention(stack: Stack) -> None:
    with pytest.raises(ValueError):
        reconcile(_Catalogue(), stack.storage, retention=timedelta(hours=-1))


def test_incomplete_names_are_validated(stack: Stack) -> None:
    for bad in ("", "../x.part", "a/b.part", "notpart.bin"):
        with pytest.raises(FileStorageError):
            stack.storage.delete_incomplete(bad)


def test_listing_reports_size_and_age(stack: Stack) -> None:
    row = stack.upload(b"12345")
    (info,) = list(stack.storage.iter_objects())
    assert info.name == row.stored_filename and info.size_bytes == 5
    assert datetime.now(UTC) - info.modified_at < timedelta(minutes=5)
