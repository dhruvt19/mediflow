"""Local evaluation storage only: no evaluator, settings, services or provider imports.

One locked writer syncs each outcome and an independent anchor before acknowledgment.
Recovery preserves torn tails in place and links a new segment to their valid prefix.
Checksums detect corruption, not malicious tampering. No report/resume CLI is provided.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from importlib import import_module
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import IO, BinaryIO, Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.evaluation.models import CheckOutcome


class StorageError(Exception):
    """Bounded infrastructure error; never includes supplied payloads."""


class StoredModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class StorageManifest(StoredModel):
    """Frozen identities, hashes and non-secret execution settings; no input text."""

    schema_version: Literal[1, 2] = 2
    run_id: UUID
    started_at: str = Field(min_length=1)
    dataset_name: str = Field(min_length=1)
    dataset_version: str = Field(min_length=1)
    dataset_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    dataset_file_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    case_ids: tuple[str, ...] = Field(min_length=1)
    configuration_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    code_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    dependency_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    provider: str = Field(min_length=1)
    model: str = Field(min_length=1)
    git_head: str | None = Field(default=None, pattern=r"^[0-9a-f]{40}$")
    evaluator_version: str = Field(min_length=1)
    assertion_lexicon_version: str = Field(min_length=1)
    prompt_versions: tuple[str, ...] = Field(min_length=1)
    dependency_versions: tuple[tuple[str, str], ...] = ()
    base_url: str
    timeout_seconds: float = Field(gt=0)
    max_attempts: int = Field(ge=1, le=3, strict=True)
    temperature: float | None
    report_context_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")

    @field_validator("case_ids")
    @classmethod
    def unique_cases(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if any(not item.strip() for item in value) or len(set(value)) != len(value):
            raise ValueError("Case identities must be nonempty and unique")
        return value

    @field_validator("base_url")
    @classmethod
    def non_secret_url(cls, value: str) -> str:
        parsed = urlsplit(value)
        valid_origin = parsed.scheme in {"http", "https"} and bool(parsed.hostname)
        sensitive_parts = (parsed.username, parsed.password, parsed.query, parsed.fragment)
        if not valid_origin or any(part is not None and part != "" for part in sensitive_parts):
            raise ValueError("Base URL must exclude credentials, query and fragment")
        return value


class StoredCheck(CheckOutcome):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)
    # A frozen stored copy keeps an immutable tuple where the live outcome
    # has a list; pydantic validates the narrower field type on load.
    evidence_refs: tuple[str, ...] = ()  # type: ignore[assignment]


class OutcomeRow(StoredModel):
    evaluator: str = Field(min_length=1)
    outcome: StoredCheck


class ExecutionMetadata(StoredModel):
    outcome: Literal["succeeded", "failed", "not_applicable"]
    error_code: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_]*$")
    latency_ms: float | None = Field(default=None, ge=0)
    attempts: int | None = Field(default=None, ge=0, strict=True)
    response_model: str | None = None
    prompt_version: str | None = None
    input_tokens: int | None = Field(default=None, ge=0, strict=True)
    output_tokens: int | None = Field(default=None, ge=0, strict=True)
    total_tokens: int | None = Field(default=None, ge=0, strict=True)


class CaseRecord(StoredModel):
    schema_version: Literal[1] = 1
    run_id: UUID
    dataset_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    case_id: str = Field(min_length=1)
    ordinal: int = Field(ge=0, strict=True)
    created_at: str = Field(min_length=1)
    state: Literal["completed", "failed", "not_applicable"]
    rows: tuple[OutcomeRow, ...] = Field(min_length=1)
    execution: ExecutionMetadata
    judge_rows: tuple[JudgeObservation, ...] = ()
    judge_failed: bool = False

    @model_validator(mode="after")
    def consistent_execution(self) -> CaseRecord:
        expected = {"completed": "succeeded", "failed": "failed"}.get(self.state, self.state)
        if self.execution.outcome != expected:
            raise ValueError("Terminal state and execution outcome disagree")
        if self.state == "failed" and self.execution.error_code is None:
            raise ValueError("Failed execution requires an error code")
        if self.state != "failed" and self.execution.error_code is not None:
            raise ValueError("Only failed execution may have an error code")
        return self


class JudgeObservation(StoredModel):
    """Canonical supplementary outcome, including the existing unavailable value."""

    case_id: str
    evaluator: Literal["semantic_judge"]
    metric: Literal["semantic_judge_score"]
    value: float | None
    passed: None = None
    failure_category: None = None
    explanation: str
    evidence_refs: tuple[str, ...] = ()
    likely_stage: str | None = None
    gating: Literal[False] = False


class SegmentHeader(StoredModel):
    schema_version: Literal[1] = 1
    run_id: UUID
    segment: int = Field(ge=1, strict=True)
    previous_hash: str | None
    previous_valid_bytes: int = Field(ge=0, strict=True)


class ProgressAnchor(StoredModel):
    """Independent committed-prefix evidence; hashes detect damage, not forgery."""

    schema_version: Literal[1] = 1
    run_id: UUID
    frozen_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    committed_count: int = Field(ge=0, strict=True)
    highest_ordinal: int = Field(ge=-1, strict=True)
    last_sequence: int = Field(ge=0, strict=True)
    last_case_id: str | None
    last_record_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    segment: int = Field(ge=1, strict=True)
    valid_bytes: int = Field(ge=1, strict=True)
    prefix_digest: str = Field(pattern=r"^[0-9a-f]{64}$")


def _canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _encode(model: BaseModel) -> bytes:
    payload = model.model_dump(mode="json")
    checksum = hashlib.sha256(_canonical(payload)).hexdigest()
    return _canonical({"payload": payload, "sha256": checksum}) + b"\n"


def _decode(line: bytes) -> dict[str, object]:
    try:
        envelope = json.loads(line)
        if set(envelope) != {"payload", "sha256"}:
            raise ValueError
        payload = envelope["payload"]
        if not isinstance(payload, dict):
            raise ValueError
        if hashlib.sha256(_canonical(payload)).hexdigest() != envelope["sha256"]:
            raise ValueError
        return payload
    except (ValueError, TypeError, KeyError) as exc:
        raise StorageError("Invalid storage record") from exc


def _sync_write(stream: IO[bytes], data: bytes) -> None:
    if stream.write(data) != len(data):
        raise StorageError("Incomplete storage write")
    stream.flush()
    os.fsync(stream.fileno())


def write_atomic_artifact(path: Path, data: bytes) -> None:
    """Sync a same-directory temporary file, then replace one artifact.

    A failed temporary file remains available for diagnosis. This is not a
    transaction across artifacts or a hardware-independent power-loss guarantee.
    """
    with NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", delete=False) as stream:
        _sync_write(stream, data)
        temporary = Path(stream.name)
    os.replace(temporary, path)
    _sync_directory(path.parent)


def _sync_directory(directory: Path) -> None:
    """Persist namespace operations on POSIX; Windows has no portable directory fsync."""
    if os.name != "nt":
        directory_flag = getattr(os, "O_DIRECTORY", None)
        if directory_flag is None:
            raise StorageError("Directory durability is not supported on this platform")
        descriptor = os.open(directory, os.O_RDONLY | directory_flag)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


def _lock(stream: BinaryIO, *, release: bool = False) -> None:
    stream.seek(0)
    if os.name == "nt":
        msvcrt = import_module("msvcrt")

        mode = msvcrt.LK_UNLCK if release else msvcrt.LK_NBLCK
        msvcrt.locking(stream.fileno(), mode, 1)
    else:
        fcntl = import_module("fcntl")

        mode = fcntl.LOCK_UN if release else fcntl.LOCK_EX | fcntl.LOCK_NB
        fcntl.flock(stream.fileno(), mode)


@contextmanager
def _writer_lock(path: Path, *, existing: bool = False) -> Iterator[None]:
    if existing and (not path.is_file() or path.stat().st_size == 0):
        raise StorageError("Existing run is missing its writer lock; manual review required")
    with path.open("r+b" if existing else "a+b") as stream:
        if path.stat().st_size == 0:
            _sync_write(stream, b"\0")
        try:
            _lock(stream)
        except OSError as exc:
            raise StorageError("Run already has a writer") from exc
        try:
            yield
        finally:
            _lock(stream, release=True)


class CaseOutcomeStore:
    """Context-bound, single-writer storage. A failed append poisons this handle."""

    def __init__(self, directory: Path, manifest: StorageManifest) -> None:
        self.directory = directory
        self._manifest = manifest
        self._records: list[CaseRecord] = []
        self._segment: Path | None = None
        self._usable = False

    @classmethod
    @contextmanager
    def open(
        cls, root: Path, manifest: StorageManifest, *, recover: bool = True
    ) -> Iterator[CaseOutcomeStore]:
        manifest = StorageManifest.model_validate_json(manifest.model_dump_json())
        directory = root / str(manifest.run_id)
        existing = directory.exists()
        if not existing:
            directory.mkdir(parents=True)
            _sync_directory(root)
        with _writer_lock(directory / "writer.lock", existing=existing):
            store = cls(directory, manifest)
            try:
                if existing:
                    store._load_existing(recover=recover)
                else:
                    store._initialize()
                store._usable = True
                yield store
            finally:
                store._usable = False

    @property
    def manifest(self) -> StorageManifest:
        return self._manifest

    @property
    def records(self) -> tuple[CaseRecord, ...]:
        return tuple(self._records)

    @property
    def pending_case_ids(self) -> tuple[str, ...]:
        return self.manifest.case_ids[len(self._records) :]

    @staticmethod
    def read_manifest(directory: Path) -> StorageManifest:
        return StorageManifest.model_validate(_decode((directory / "manifest.json").read_bytes()))

    def finalization_time(self) -> str:
        """Seal complete records and freeze report time for deterministic reconstruction."""
        if self.pending_case_ids or not self._usable:
            raise StorageError("Incomplete or unwritable run cannot be finalized")
        self.validate_progress(self.directory, self.manifest)
        path = self.directory / "finalization.json"
        journal_hash = hashlib.sha256(
            b"".join(p.read_bytes() for p in sorted(self.directory.glob("cases-*.jsonl")))
        ).hexdigest()
        if path.exists():
            payload = json.loads(path.read_bytes())
            if set(payload) != {"run_id", "journal_hash", "created_at"}:
                raise StorageError("Invalid finalization metadata")
            if (
                payload["run_id"] != str(self.manifest.run_id)
                or payload["journal_hash"] != journal_hash
            ):
                raise StorageError("Finalization identity mismatch")
            created_at = str(payload["created_at"])
            datetime.fromisoformat(created_at)
            return created_at
        created_at = datetime.now(UTC).isoformat()
        write_atomic_artifact(
            path,
            _canonical(
                {
                    "run_id": str(self.manifest.run_id),
                    "journal_hash": journal_hash,
                    "created_at": created_at,
                }
            ),
        )
        return created_at

    def _initialize(self) -> None:
        if self.manifest.schema_version != 2:
            raise StorageError("Unanchored storage protocol requires manual review")
        with (self.directory / "manifest.json").open("xb") as stream:
            _sync_write(stream, _encode(self.manifest))
        self._new_segment(None, 0, 1)

    def _new_segment(self, previous_hash: str | None, valid_bytes: int, number: int) -> None:
        self._segment = self.directory / f"cases-{number:06d}.jsonl"
        header = SegmentHeader(
            run_id=self.manifest.run_id,
            segment=number,
            previous_hash=previous_hash,
            previous_valid_bytes=valid_bytes,
        )
        with self._segment.open("xb") as stream:
            _sync_write(stream, _encode(header))
        self._persist_anchor(self._records)

    def _anchor_for(self, records: list[CaseRecord], valid_bytes: int) -> ProgressAnchor:
        segments = sorted(self.directory.glob("cases-*.jsonl"))
        digest = hashlib.sha256()
        for index, path in enumerate(segments):
            data = path.read_bytes()
            if index == len(segments) - 1:
                data = data[:valid_bytes]
            digest.update(_canonical([path.name, len(data)]))
            digest.update(data)
        last = records[-1] if records else None
        return ProgressAnchor(
            run_id=self.manifest.run_id,
            frozen_fingerprint=hashlib.sha256(_encode(self.manifest)).hexdigest(),
            committed_count=len(records),
            highest_ordinal=len(records) - 1,
            last_sequence=len(records),
            last_case_id=last.case_id if last else None,
            last_record_hash=hashlib.sha256(_encode(last)).hexdigest() if last else None,
            segment=len(segments),
            valid_bytes=valid_bytes,
            prefix_digest=digest.hexdigest(),
        )

    def _persist_anchor(self, records: list[CaseRecord]) -> None:
        if self._segment is None:
            raise StorageError("Missing journal segment")
        anchor = self._anchor_for(records, self._segment.stat().st_size)
        write_atomic_artifact(self.directory / "progress.json", _encode(anchor))

    @classmethod
    def validate_progress(cls, directory: Path, manifest: StorageManifest) -> CaseOutcomeStore:
        """Read-only integrity decision: never repairs, creates or adopts records."""
        store = cls(directory, manifest)
        try:
            _, _, torn = store._read_progress()
            if torn and not store.pending_case_ids:
                raise StorageError("Uncommitted tail requires manual review")
        except (OSError, ValueError, TypeError, KeyError) as exc:
            raise StorageError("Invalid durable evidence; manual review required") from exc
        return store

    def _read_progress(self) -> tuple[str | None, int, bool]:
        if self.read_manifest(self.directory) != self.manifest:
            raise StorageError("Frozen manifest mismatch or corruption")
        if self.manifest.schema_version != 2:
            raise StorageError("Unanchored storage protocol requires manual review")
        anchor = ProgressAnchor.model_validate(
            _decode((self.directory / "progress.json").read_bytes())
        )
        if self.manifest.report_context_hash is not None:
            context_hash = hashlib.sha256(
                (self.directory / "report-context.json").read_bytes()
            ).hexdigest()
            if context_hash != self.manifest.report_context_hash:
                raise StorageError("Frozen report context mismatch")
        previous_hash = None
        valid_bytes = 0
        torn = False
        segments = sorted(self.directory.glob("cases-*.jsonl"))
        if not segments:
            raise StorageError("Missing committed journal; manual review required")
        for index, segment in enumerate(segments, 1):
            if segment.name != f"cases-{index:06d}.jsonl":
                raise StorageError("Invalid segment sequence")
            data = segment.read_bytes()
            lines = data.splitlines(keepends=True)
            if not lines or not lines[0].endswith(b"\n"):
                raise StorageError("Incomplete segment header")
            expected = SegmentHeader(
                run_id=self.manifest.run_id,
                segment=index,
                previous_hash=previous_hash,
                previous_valid_bytes=valid_bytes,
            )
            if lines[0] != _encode(expected):
                raise StorageError("Invalid segment recovery link")
            valid_bytes = len(lines[0])
            torn = False
            for line in lines[1:]:
                if not line.endswith(b"\n"):
                    torn = True
                    break
                try:
                    record = CaseRecord.model_validate(_decode(line))
                except ValueError as exc:
                    raise StorageError("Invalid case schema") from exc
                self._check_next(record)
                self._records.append(record)
                valid_bytes += len(line)
            previous_hash = hashlib.sha256(data).hexdigest()
        if anchor != self._anchor_for(self._records, valid_bytes):
            raise StorageError("Progress anchor and journal disagree; manual review required")
        self._segment = segments[-1]
        return previous_hash, valid_bytes, torn

    def _load_existing(self, *, recover: bool) -> None:
        try:
            previous_hash, valid_bytes, torn = self._read_progress()
            closed = (self.directory / "finalization.json").exists()
            if closed:
                payload = json.loads((self.directory / "finalization.json").read_bytes())
                journal_hash = hashlib.sha256(
                    b"".join(p.read_bytes() for p in sorted(self.directory.glob("cases-*.jsonl")))
                ).hexdigest()
                if (
                    self.pending_case_ids
                    or torn
                    or set(payload) != {"run_id", "journal_hash", "created_at"}
                    or payload["run_id"] != str(self.manifest.run_id)
                    or payload["journal_hash"] != journal_hash
                ):
                    raise StorageError("Invalid finalized run; manual review required")
                datetime.fromisoformat(payload["created_at"])
            if (self.directory / "completion.json").exists():
                if not closed:
                    raise StorageError("Completed run has no finalization evidence")
                from app.evaluation.publication import verify_completed_reports

                verify_completed_reports(self.directory.parent, self.manifest.run_id)
            if not recover and self.pending_case_ids:
                raise StorageError("Incomplete run cannot be finalized offline")
            if torn and (closed or not self.pending_case_ids or not recover):
                raise StorageError("Uncommitted tail requires manual review")
            # Validation precedes any durability acknowledgment or recovery artifact.
            for path in [
                *sorted(self.directory.glob("cases-*.jsonl")),
                self.directory / "progress.json",
            ]:
                with path.open("r+b") as stream:
                    os.fsync(stream.fileno())
            _sync_directory(self.directory)
            if torn:
                self._new_segment(
                    previous_hash, valid_bytes, len(list(self.directory.glob("cases-*.jsonl"))) + 1
                )
        except (OSError, ValueError, TypeError, KeyError) as exc:
            raise StorageError("Invalid durable evidence; manual review required") from exc

    def _check_next(self, record: CaseRecord) -> None:
        ordinal = len(self._records)
        if (
            record.run_id != self.manifest.run_id
            or record.dataset_hash != self.manifest.dataset_hash
            or record.ordinal != ordinal
            or ordinal >= len(self.manifest.case_ids)
            or record.case_id != self.manifest.case_ids[ordinal]
        ):
            raise StorageError("Case identity, order or uniqueness mismatch")

    def append(self, record: CaseRecord) -> None:
        if not self._usable or self._segment is None:
            raise StorageError("Storage handle is not writable")
        record = CaseRecord.model_validate_json(record.model_dump_json())
        self._check_next(record)
        try:
            with self._segment.open("ab") as stream:
                _sync_write(stream, _encode(record))
            # A full line ahead of the anchor is NOT automatically adopted on recovery.
            self._persist_anchor([*self._records, record])
        except (OSError, StorageError) as exc:
            self._usable = False
            raise StorageError("Checkpoint persistence failed; execution must stop") from exc
        self._records.append(record)
