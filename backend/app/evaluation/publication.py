"""Durable report publication; renderers and measurement contracts remain unchanged."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any
from uuid import UUID

from app.evaluation.durability import CaseOutcomeStore, StorageError, write_atomic_artifact
from app.evaluation.models import EvaluationRunReport
from app.evaluation.reporting import render_json, render_markdown, render_text


def publish_durable_reports(
    report: EvaluationRunReport, directory: Path, store: CaseOutcomeStore
) -> tuple[Path, Path]:
    """Publish one complete report set; the verifiable completion marker is last."""
    if report.run_id != str(store.manifest.run_id) or store.pending_case_ids:
        raise StorageError("Report identity or checkpoint population is incomplete")
    validated = CaseOutcomeStore.validate_progress(store.directory, store.manifest)
    if validated.records != store.records or validated.pending_case_ids:
        raise StorageError("Report checkpoint population changed")
    rendered = {
        "json": render_json(report).encode("utf-8"),
        "txt": render_text(report).encode("utf-8"),
        "md": render_markdown(report).encode("utf-8"),
    }
    marker = {
        "schema_version": 1,
        "run_id": report.run_id,
        "case_count": len(store.records),
        "manifest_hash": hashlib.sha256(
            (store.directory / "manifest.json").read_bytes()
        ).hexdigest(),
        "context_hash": hashlib.sha256(
            (store.directory / "report-context.json").read_bytes()
        ).hexdigest(),
        "finalization_hash": hashlib.sha256(
            (store.directory / "finalization.json").read_bytes()
        ).hexdigest(),
        "reports": {
            extension: hashlib.sha256(data).hexdigest() for extension, data in rendered.items()
        },
    }
    marker_bytes = json.dumps(marker, sort_keys=True, separators=(",", ":")).encode()
    marker_path = store.directory / "completion.json"
    if marker_path.exists() and marker_path.read_bytes() != marker_bytes:
        raise StorageError("Existing completed report set differs from reconstruction")
    for extension, data in rendered.items():
        path = directory / f"{report.run_id}.{extension}"
        write_atomic_artifact(path, data)
        if path.read_bytes() != data:
            raise StorageError("Published report verification failed")
    _verify_artifacts(directory, report.run_id, marker)
    write_atomic_artifact(marker_path, marker_bytes)
    verify_completed_reports(directory, store.manifest.run_id)
    return directory / f"{report.run_id}.json", directory / f"{report.run_id}.txt"


def verify_completed_reports(directory: Path, run_id: UUID) -> None:
    """Readers must check the marker and referenced hashes, not JSON existence."""
    identity = str(UUID(str(run_id)))
    run_directory = directory / identity
    marker = json.loads((run_directory / "completion.json").read_bytes())
    _verify_artifacts(directory, identity, marker)


def _verify_artifacts(directory: Path, identity: str, marker: dict[str, Any]) -> None:
    run_directory = directory / identity
    manifest = CaseOutcomeStore.read_manifest(run_directory)
    validated = CaseOutcomeStore.validate_progress(run_directory, manifest)
    if validated.pending_case_ids:
        raise StorageError("Completed checkpoint population is incomplete")
    if (
        marker.get("schema_version") != 1
        or marker.get("run_id") != identity
        or marker.get("case_count") != len(manifest.case_ids)
        or set(marker.get("reports", {})) != {"json", "txt", "md"}
    ):
        raise StorageError("Invalid completion marker")
    for filename, field in (
        ("manifest.json", "manifest_hash"),
        ("report-context.json", "context_hash"),
        ("finalization.json", "finalization_hash"),
    ):
        if hashlib.sha256((run_directory / filename).read_bytes()).hexdigest() != marker.get(field):
            raise StorageError("Completion metadata hash mismatch")
    finalization = json.loads((run_directory / "finalization.json").read_bytes())
    journal = b"".join(p.read_bytes() for p in sorted(run_directory.glob("cases-*.jsonl")))
    if hashlib.sha256(journal).hexdigest() != finalization.get("journal_hash"):
        raise StorageError("Completed checkpoint stream hash mismatch")
    for extension, checksum in marker["reports"].items():
        if (
            hashlib.sha256((directory / f"{identity}.{extension}").read_bytes()).hexdigest()
            != checksum
        ):
            raise StorageError("Report-set hash mismatch")
