"""Storage-only tests: --noconftest, disabled plugin autoload, no runtime services."""

import hashlib
import json
import os
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO, Self
from uuid import UUID

import pytest
from pydantic import ValidationError

from app.evaluation import durability
from app.evaluation.durability import (
    CaseOutcomeStore,
    CaseRecord,
    ExecutionMetadata,
    OutcomeRow,
    StorageError,
    StorageManifest,
    StoredCheck,
)


def evidence_bytes(directory: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in directory.iterdir() if p.is_file()}


def rewrite_anchor(directory: Path, **updates: object) -> None:
    path = directory / "progress.json"
    envelope = json.loads(path.read_bytes())
    envelope["payload"].update(updates)
    canonical = json.dumps(envelope["payload"], sort_keys=True, separators=(",", ":")).encode()
    envelope["sha256"] = hashlib.sha256(canonical).hexdigest()
    path.write_bytes(json.dumps(envelope).encode())


@pytest.mark.parametrize(
    "damage",
    [
        "missing_journal",
        "truncate",
        "missing_anchor",
        "corrupt_anchor",
        "foreign_anchor",
        "fingerprint",
        "ahead",
        "duplicate",
        "gap",
        "malformed",
        "branch",
        "legacy",
    ],
)
def test_recovery_rejects_damaged_committed_evidence_without_artifacts(
    tmp_path: Path, manifest: StorageManifest, damage: str
) -> None:
    with CaseOutcomeStore.open(tmp_path, manifest) as store:
        store.append(case_record(manifest))
        store.append(case_record(manifest, 1))
    directory = tmp_path / str(manifest.run_id)
    journal = directory / "cases-000001.jsonl"
    lines = journal.read_bytes().splitlines(keepends=True)
    if damage == "missing_journal":
        journal.unlink()
    elif damage == "truncate":
        journal.write_bytes(b"".join(lines[:-1]))
    elif damage == "missing_anchor":
        (directory / "progress.json").unlink()
    elif damage == "corrupt_anchor":
        (directory / "progress.json").write_bytes(b"corrupt")
    elif damage == "foreign_anchor":
        rewrite_anchor(directory, run_id=str(UUID(int=1)))
    elif damage == "fingerprint":
        rewrite_anchor(directory, frozen_fingerprint="f" * 64)
    elif damage == "ahead":
        rewrite_anchor(directory, committed_count=3, highest_ordinal=2, last_sequence=3)
    elif damage == "duplicate":
        journal.write_bytes(b"".join([*lines, lines[-1]]))
    elif damage == "gap":
        journal.write_bytes(lines[0] + lines[-1])
    elif damage == "malformed":
        journal.write_bytes(b"".join(lines) + b"{}\n")
    elif damage == "branch":
        (directory / "cases-000002.jsonl").write_bytes(lines[0])
    else:
        manifest = manifest.model_copy(update={"schema_version": 1})
        (directory / "manifest.json").write_bytes(durability._encode(manifest))
    before = evidence_bytes(directory)
    with pytest.raises(StorageError), CaseOutcomeStore.open(tmp_path, manifest):
        pytest.fail("Damaged history exposed a writable handle")
    assert evidence_bytes(directory) == before


def test_missing_final_recovery_segment_is_not_recreated(
    tmp_path: Path, manifest: StorageManifest
) -> None:
    with CaseOutcomeStore.open(tmp_path, manifest) as store:
        store.append(case_record(manifest))
    directory = tmp_path / str(manifest.run_id)
    with (directory / "cases-000001.jsonl").open("ab") as stream:
        stream.write(b'{"torn":')
    with CaseOutcomeStore.open(tmp_path, manifest) as store:
        assert store.pending_case_ids == ("case-b",)
        store.append(case_record(manifest, 1))
    (directory / "cases-000002.jsonl").unlink()
    before = evidence_bytes(directory)
    with pytest.raises(StorageError, match="anchor"), CaseOutcomeStore.open(tmp_path, manifest):
        pytest.fail("Missing anchored segment was recreated")
    assert evidence_bytes(directory) == before


@pytest.mark.parametrize(
    "failure", ["anchor_write", "anchor_flush", "anchor_fsync", "replace", "directory"]
)
def test_journal_ahead_crash_window_never_acknowledges_or_replays(
    tmp_path: Path, manifest: StorageManifest, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    with CaseOutcomeStore.open(tmp_path, manifest) as store:
        store.append(case_record(manifest))
        original_anchor = (store.directory / "progress.json").read_bytes()
        with monkeypatch.context() as patch:
            if failure in {"anchor_write", "anchor_flush"}:
                original_temporary = durability.NamedTemporaryFile

                class FaultyTemporary:
                    def __enter__(self) -> Self:
                        self.stream = original_temporary(
                            dir=store.directory, prefix=".progress.json.", delete=False
                        )
                        return self

                    def __exit__(self, *args: object) -> None:
                        self.stream.close()

                    def write(self, data: bytes) -> int:
                        if failure == "anchor_write":
                            raise OSError("synthetic anchor write failure")
                        return self.stream.write(data)

                    def flush(self) -> None:
                        raise OSError("synthetic anchor flush failure")

                patch.setattr(durability, "NamedTemporaryFile", lambda **_: FaultyTemporary())
            elif failure == "replace":

                def fail_replace(*args: object) -> None:
                    raise OSError("synthetic anchor replacement failure")

                patch.setattr(durability.os, "replace", fail_replace)
            elif failure == "directory":

                def fail_directory(*args: object) -> None:
                    raise OSError("synthetic directory durability failure")

                patch.setattr(durability, "_sync_directory", fail_directory)
            else:
                original_sync = os.fsync
                calls = 0

                def fail_second_sync(fd: int) -> None:
                    nonlocal calls
                    calls += 1
                    if calls == 2:
                        raise OSError("synthetic anchor fsync failure")
                    original_sync(fd)

                patch.setattr(durability.os, "fsync", fail_second_sync)
            with pytest.raises(StorageError, match="execution must stop"):
                store.append(case_record(manifest, 1))
            assert store.records == (case_record(manifest),)
            assert store.pending_case_ids == ("case-b",)
            with pytest.raises(StorageError, match="not writable"):
                store.append(case_record(manifest, 1))
        directory = store.directory
    before = evidence_bytes(directory)
    if failure == "directory":
        # Replace succeeded but namespace persistence/acknowledgment was uncertain.
        # Matching evidence may be recognized only after validation and resync;
        # it never authorizes another provider execution for the recorded case.
        with CaseOutcomeStore.open(tmp_path, manifest) as recovered:
            assert recovered.records == (case_record(manifest), case_record(manifest, 1))
            assert not recovered.pending_case_ids
    else:
        assert (directory / "progress.json").read_bytes() == original_anchor
        with pytest.raises(StorageError, match="anchor"), CaseOutcomeStore.open(tmp_path, manifest):
            pytest.fail("Unanchored complete record was adopted")
    assert evidence_bytes(directory) == before


@pytest.mark.parametrize(
    "field,value",
    [
        ("last_case_id", "other"),
        ("last_record_hash", "f" * 64),
        ("highest_ordinal", 1),
        ("last_sequence", 2),
        ("prefix_digest", "f" * 64),
        ("valid_bytes", 1),
        ("schema_version", 2),
    ],
)
def test_anchor_fields_independently_bind_committed_progress(
    tmp_path: Path, manifest: StorageManifest, field: str, value: object
) -> None:
    with CaseOutcomeStore.open(tmp_path, manifest) as store:
        store.append(case_record(manifest))
    directory = tmp_path / str(manifest.run_id)
    rewrite_anchor(directory, **{field: value})
    before = evidence_bytes(directory)
    with pytest.raises(StorageError), CaseOutcomeStore.open(tmp_path, manifest):
        pytest.fail("Changed progress identity was accepted")
    assert evidence_bytes(directory) == before


def test_recovery_segment_crash_window_preserves_both_segments(
    tmp_path: Path, manifest: StorageManifest, monkeypatch: pytest.MonkeyPatch
) -> None:
    with CaseOutcomeStore.open(tmp_path, manifest) as store:
        store.append(case_record(manifest))
    directory = tmp_path / str(manifest.run_id)
    with (directory / "cases-000001.jsonl").open("ab") as stream:
        stream.write(b'{"torn":')
    before = evidence_bytes(directory)

    def fail_replace(*args: object) -> None:
        raise OSError("synthetic recovery anchor failure")

    with monkeypatch.context() as patch:
        patch.setattr(durability.os, "replace", fail_replace)
        with pytest.raises(StorageError), CaseOutcomeStore.open(tmp_path, manifest):
            pytest.fail("Failed rollover exposed pending cases")
    after = evidence_bytes(directory)
    assert all(after[name] == data for name, data in before.items())
    assert "cases-000002.jsonl" in after
    with pytest.raises(StorageError, match="anchor"), CaseOutcomeStore.open(tmp_path, manifest):
        pytest.fail("Unanchored rollover was silently adopted")
    assert evidence_bytes(directory) == after


@pytest.fixture(name="manifest")
def storage_manifest() -> StorageManifest:
    return StorageManifest(
        run_id=UUID("12345678-1234-1234-1234-123456789abc"),
        started_at="2026-10-13T00:00:00Z",
        dataset_name="synthetic",
        dataset_version="1.0.0",
        dataset_hash="a" * 64,
        dataset_file_hash="b" * 64,
        case_ids=("case-a", "case-b"),
        configuration_hash="c" * 64,
        code_hash="d" * 64,
        dependency_hash="e" * 64,
        provider="fake",
        model="fake-model",
        evaluator_version="synthetic-1",
        assertion_lexicon_version="synthetic-1",
        prompt_versions=("synthetic-v1",),
        base_url="https://example.invalid/v1",
        timeout_seconds=90,
        max_attempts=3,
        temperature=0,
    )


def case_record(manifest: StorageManifest, ordinal: int = 0) -> CaseRecord:
    return CaseRecord(
        run_id=manifest.run_id,
        dataset_hash=manifest.dataset_hash,
        case_id=manifest.case_ids[ordinal],
        ordinal=ordinal,
        created_at="2026-10-13T00:00:01Z",
        state="completed",
        rows=(
            OutcomeRow(
                evaluator="synthetic",
                outcome=StoredCheck(metric="schema_validity", value=1, passed=True),
            ),
        ),
        execution=ExecutionMetadata(outcome="succeeded", latency_ms=10, attempts=1),
    )


def test_committed_results_survive_reopening(tmp_path: Path, manifest: StorageManifest) -> None:
    first = case_record(manifest)
    with CaseOutcomeStore.open(tmp_path, manifest) as store:
        store.append(first)
        assert store.records == (first,)
        assert store.pending_case_ids == ("case-b",)
    with CaseOutcomeStore.open(tmp_path, manifest) as recovered:
        assert recovered.records == (first,)
        recovered.append(case_record(manifest, 1))
        assert recovered.pending_case_ids == ()
    with CaseOutcomeStore.open(tmp_path, manifest) as recovered:
        assert len(recovered.records) == 2


def test_flush_and_sync_before_acknowledgement(
    tmp_path: Path, manifest: StorageManifest, monkeypatch: pytest.MonkeyPatch
) -> None:
    with CaseOutcomeStore.open(tmp_path, manifest) as store:
        real_sync = os.fsync
        synced = []

        def inspect_before_sync(fd: int) -> None:
            assert not store.records
            data = (store.directory / "cases-000001.jsonl").read_bytes()
            assert json.loads(data.splitlines()[-1])["payload"]["case_id"] == "case-a"
            real_sync(fd)
            synced.append(fd)

        monkeypatch.setattr(durability.os, "fsync", inspect_before_sync)
        store.append(case_record(manifest))
        # Journal, anchor temporary file, then containing directory on POSIX.
        assert len(synced) == (2 if os.name == "nt" else 3)
        anchor = json.loads((store.directory / "progress.json").read_bytes())["payload"]
        assert anchor["committed_count"] == 1
        assert anchor["last_case_id"] == "case-a"
        assert len(store.records) == 1


@pytest.mark.parametrize("stage", ["write", "short_write", "flush", "fsync"])
def test_persistence_failure_does_not_acknowledge_or_allow_next_case(
    tmp_path: Path, manifest: StorageManifest, monkeypatch: pytest.MonkeyPatch, stage: str
) -> None:
    with CaseOutcomeStore.open(tmp_path, manifest) as store:
        first = case_record(manifest)
        store.append(first)
        original_open = Path.open

        class FaultyStream:
            def __init__(self, stream: BinaryIO) -> None:
                self.stream = stream

            def write(self, data: bytes) -> int:
                if stage == "write":
                    raise OSError("synthetic disk full")
                if stage == "short_write":
                    return self.stream.write(data[: len(data) // 2])
                return self.stream.write(data)

            def flush(self) -> None:
                raise OSError("synthetic flush failure")

        @contextmanager
        def fail_open(path: Path, mode: str = "r") -> Iterator[FaultyStream]:
            assert mode == "ab"
            with original_open(path, mode) as stream:
                yield FaultyStream(stream)

        def fail_fsync(_fd: int) -> None:
            raise OSError("synthetic fsync failure")

        if stage == "fsync":
            monkeypatch.setattr(durability.os, "fsync", fail_fsync)
        else:
            monkeypatch.setattr(Path, "open", fail_open)
        with pytest.raises(StorageError, match="execution must stop"):
            store.append(case_record(manifest, 1))
        assert store.records == (first,)
        assert store.pending_case_ids == ("case-b",)
        with pytest.raises(StorageError, match="not writable"):
            store.append(case_record(manifest, 1))


def test_torn_tail_is_preserved_and_recovery_links_new_segment(
    tmp_path: Path, manifest: StorageManifest
) -> None:
    with CaseOutcomeStore.open(tmp_path, manifest) as store:
        store.append(case_record(manifest))
        segment = store.directory / "cases-000001.jsonl"
    with segment.open("ab") as stream:
        stream.write(b'{"payload":')
    original = segment.read_bytes()
    with CaseOutcomeStore.open(tmp_path, manifest) as recovered:
        assert recovered.pending_case_ids == ("case-b",)
        recovered.append(case_record(manifest, 1))
        assert (recovered.directory / "cases-000002.jsonl").exists()
    assert segment.read_bytes() == original
    with CaseOutcomeStore.open(tmp_path, manifest) as recovered:
        assert len(recovered.records) == 2


@pytest.mark.parametrize("change", ["duplicate", "reorder", "run", "dataset"])
def test_identity_order_and_duplicate_rejection(
    tmp_path: Path, manifest: StorageManifest, change: str
) -> None:
    with CaseOutcomeStore.open(tmp_path, manifest) as store:
        record = case_record(manifest)
        if change == "duplicate":
            store.append(record)
        elif change == "reorder":
            record = case_record(manifest, 1)
        elif change == "run":
            record = record.model_copy(update={"run_id": UUID(int=1)})
        else:
            record = record.model_copy(update={"dataset_hash": "f" * 64})
        before = (store.directory / "cases-000001.jsonl").read_bytes()
        with pytest.raises(StorageError, match="identity"):
            store.append(record)
        assert (store.directory / "cases-000001.jsonl").read_bytes() == before


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("dataset_hash", "f" * 64),
        ("dataset_version", "2.0.0"),
        ("case_ids", ("case-b", "case-a")),
        ("configuration_hash", "f" * 64),
        ("code_hash", "f" * 64),
        ("dependency_hash", "f" * 64),
        ("provider", "other"),
        ("model", "other"),
        ("timeout_seconds", 30),
        ("max_attempts", 2),
        ("temperature", 0.5),
        ("base_url", "https://other.invalid/v1"),
    ],
)
def test_changed_frozen_inputs_cannot_reopen(
    tmp_path: Path, manifest: StorageManifest, field: str, value: object
) -> None:
    with CaseOutcomeStore.open(tmp_path, manifest) as store:
        store.append(case_record(manifest))
    before = {p.name: p.read_bytes() for p in store.directory.iterdir()}
    with (
        pytest.raises(StorageError, match="manifest"),
        CaseOutcomeStore.open(tmp_path, manifest.model_copy(update={field: value})),
    ):
        pytest.fail("Changed input was accepted")
    assert {p.name: p.read_bytes() for p in store.directory.iterdir()} == before


@pytest.mark.parametrize("damage", ["checksum", "duplicate", "manifest", "header", "gap"])
def test_corrupt_evidence_is_rejected_without_repair(
    tmp_path: Path, manifest: StorageManifest, damage: str
) -> None:
    with CaseOutcomeStore.open(tmp_path, manifest) as store:
        store.append(case_record(manifest))
    path = store.directory / "cases-000001.jsonl"
    data = path.read_bytes()
    if damage == "checksum":
        path.write_bytes(data.replace(b'"value":1.0', b'"value":0.0'))
    elif damage == "duplicate":
        path.write_bytes(data + data.splitlines(keepends=True)[-1])
    elif damage == "manifest":
        (store.directory / "manifest.json").unlink()
    elif damage == "header":
        path.write_bytes(b'{"partial":')
    else:
        path.rename(store.directory / "cases-000002.jsonl")
    before = {p.name: p.read_bytes() for p in store.directory.iterdir()}
    with pytest.raises(StorageError), CaseOutcomeStore.open(tmp_path, manifest):
        pytest.fail("Corrupt evidence was accepted")
    assert {p.name: p.read_bytes() for p in store.directory.iterdir()} == before


def test_second_process_cannot_acquire_writer_lock(
    tmp_path: Path, manifest: StorageManifest
) -> None:
    script = (
        "import sys\n"
        "from pathlib import Path\n"
        "from app.evaluation.durability import CaseOutcomeStore, StorageManifest, StorageError\n"
        "m=StorageManifest.model_validate_json(sys.argv[2])\n"
        "try:\n"
        " with CaseOutcomeStore.open(Path(sys.argv[1]),m): sys.exit(2)\n"
        "except StorageError as exc:\n"
        " sys.exit(0 if str(exc)=='Run already has a writer' else 3)\n"
    )
    with CaseOutcomeStore.open(tmp_path, manifest) as store:
        result = subprocess.run(
            [sys.executable, "-B", "-c", script, str(tmp_path), manifest.model_dump_json()],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
        assert result.returncode == 0, result.stderr
        assert not store.records
    with CaseOutcomeStore.open(tmp_path, manifest) as store:
        store.append(case_record(manifest))


def test_closed_handle_cannot_write(tmp_path: Path, manifest: StorageManifest) -> None:
    with CaseOutcomeStore.open(tmp_path, manifest) as store:
        pass
    with pytest.raises(StorageError, match="not writable"):
        store.append(case_record(manifest))


def test_abrupt_process_exit_preserves_committed_case_and_releases_lock(
    tmp_path: Path, manifest: StorageManifest
) -> None:
    script = (
        "import os,sys\n"
        "from pathlib import Path\n"
        "from app.evaluation.durability import CaseOutcomeStore,StorageManifest,CaseRecord\n"
        "m=StorageManifest.model_validate_json(sys.argv[2])\n"
        "r=CaseRecord.model_validate_json(sys.argv[3])\n"
        "with CaseOutcomeStore.open(Path(sys.argv[1]),m) as s:\n"
        " s.append(r)\n"
        " os._exit(0)\n"
    )
    first = case_record(manifest)
    result = subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            script,
            str(tmp_path),
            manifest.model_dump_json(),
            first.model_dump_json(),
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
    with CaseOutcomeStore.open(tmp_path, manifest) as recovered:
        assert recovered.records == (first,)
        assert recovered.pending_case_ids == ("case-b",)


def test_nested_artifact_schema_cannot_accept_raw_payload(manifest: StorageManifest) -> None:
    payload = case_record(manifest).model_dump()
    payload["rows"][0]["outcome"]["draft"] = "secret-marker"
    with pytest.raises(ValidationError):
        CaseRecord.model_validate(payload)


@pytest.mark.parametrize("field", ["prompt", "completion", "draft", "api_key", "exception"])
def test_raw_payload_fields_are_rejected(manifest: StorageManifest, field: str) -> None:
    with pytest.raises(ValidationError):
        CaseRecord.model_validate({**case_record(manifest).model_dump(), field: "secret-marker"})
    with pytest.raises(ValidationError):
        StorageManifest.model_validate({**manifest.model_dump(), field: "secret-marker"})


@pytest.mark.parametrize(
    "url",
    ["https://user:secret@example.invalid", "https://example.invalid?k=secret", "file:///tmp/x"],
)
def test_secret_bearing_or_invalid_urls_rejected(manifest: StorageManifest, url: str) -> None:
    with pytest.raises(ValidationError):
        StorageManifest.model_validate({**manifest.model_dump(), "base_url": url})


@pytest.mark.parametrize("state", ["failed", "not_applicable"])
def test_terminal_states_round_trip(tmp_path: Path, manifest: StorageManifest, state: str) -> None:
    record = CaseRecord.model_validate(
        {
            **case_record(manifest).model_dump(),
            "state": state,
            "execution": {
                "outcome": state,
                "error_code": "llm_timeout" if state == "failed" else None,
            },
        }
    )
    with CaseOutcomeStore.open(tmp_path, manifest) as store:
        store.append(record)
    with CaseOutcomeStore.open(tmp_path, manifest) as store:
        assert store.records == (record,)


def test_invalid_and_nonfinite_metadata_rejected(manifest: StorageManifest) -> None:
    with pytest.raises(ValidationError):
        ExecutionMetadata(outcome="succeeded", latency_ms=float("nan"))
    with pytest.raises(ValidationError):
        StoredCheck(metric="synthetic", value=float("inf"))
    with pytest.raises(ValidationError):
        CaseRecord.model_validate({**case_record(manifest).model_dump(), "state": "failed"})


def test_caller_error_leaves_current_case_unresolved(
    tmp_path: Path, manifest: StorageManifest
) -> None:
    first = case_record(manifest)
    with (
        pytest.raises(RuntimeError, match="synthetic scoring failure"),
        CaseOutcomeStore.open(tmp_path, manifest) as store,
    ):
        store.append(first)
        raise RuntimeError("synthetic scoring failure")
    with CaseOutcomeStore.open(tmp_path, manifest) as recovered:
        assert recovered.records == (first,)
        assert recovered.pending_case_ids == ("case-b",)


def test_manifest_and_stored_outcomes_are_immutable(manifest: StorageManifest) -> None:
    record = case_record(manifest)
    with pytest.raises(ValidationError, match="frozen"):
        manifest.max_attempts = 1
    with pytest.raises(ValidationError, match="frozen"):
        record.rows[0].outcome.value = 0


def test_recovery_link_detects_changed_preserved_tail(
    tmp_path: Path, manifest: StorageManifest
) -> None:
    with CaseOutcomeStore.open(tmp_path, manifest) as store:
        store.append(case_record(manifest))
        first = store.directory / "cases-000001.jsonl"
    with first.open("ab") as stream:
        stream.write(b'{"partial":')
    with CaseOutcomeStore.open(tmp_path, manifest) as recovered:
        recovered.append(case_record(manifest, 1))
    with first.open("ab") as stream:
        stream.write(b"changed")
    before = {p.name: p.read_bytes() for p in store.directory.iterdir()}
    with (
        pytest.raises(StorageError, match="recovery link"),
        CaseOutcomeStore.open(tmp_path, manifest),
    ):
        pytest.fail("Changed recovery ancestry was accepted")
    assert {p.name: p.read_bytes() for p in store.directory.iterdir()} == before
