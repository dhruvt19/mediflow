"""Durable live-evaluation orchestration; offline finalization never creates a client."""

from __future__ import annotations

import hashlib
import json
import platform
import subprocess
from collections.abc import Callable
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict

from app.core.config import Settings, get_settings
from app.evaluation.configuration import EvaluationConfiguration
from app.evaluation.datasets.loader import load_dataset
from app.evaluation.datasets.models import EvaluationDataset
from app.evaluation.durability import (
    CaseOutcomeStore,
    StorageError,
    StorageManifest,
    write_atomic_artifact,
)
from app.evaluation.errors import EvaluationError
from app.evaluation.judge import SemanticJudge
from app.evaluation.live_llm import (
    create_opt_in_llm_client,
    documentation_agent_cases,
    live_llm_refusal,
    reconstruct_live_report,
    run_live_documentation_evaluation,
    skipped_live_cases,
)
from app.evaluation.models import EvaluationRunReport
from app.evaluation.paths import dataset_path
from app.evaluation.provenance import dataset_fingerprint
from app.evaluation.publication import publish_durable_reports
from app.evaluation.runner import RunManifest, manifest_from_settings
from app.evaluation.version import EVALUATOR_VERSION
from app.llm.assertion_lexicon import ASSERTION_LEXICON_VERSION
from app.llm.client import LlmClient


class ReportContext(BaseModel):
    """Allow-listed report inputs, not Settings or dataset narratives."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    schema_version: Literal[1] = 1
    configuration: EvaluationConfiguration
    report_manifest: RunManifest
    requested_count: int
    executed_case_ids: tuple[str, ...]
    skipped_case_ids: tuple[str, ...]
    judge_label: str | None = None


def _json_bytes(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _source_hash() -> str:
    root = Path(__file__).resolve().parents[1]
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*.py")):
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def _dependencies() -> tuple[tuple[str, str], ...]:
    dependencies = [("python", platform.python_version())]
    for package in (
        "httpx",
        "httpcore",
        "pydantic",
        "pydantic-core",
        "pydantic-settings",
        "sqlalchemy",
    ):
        try:
            installed = version(package)
        except PackageNotFoundError:
            installed = "unavailable"
        dependencies.append((package, installed))
    return tuple(dependencies)


def _git_head() -> str | None:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=Path(__file__).resolve().parents[3],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=5,
        ).strip()
    except (OSError, subprocess.SubprocessError):
        return None


def _manifest(
    dataset: EvaluationDataset,
    settings: Settings,
    context: ReportContext,
    dataset_file: Path,
    previous: StorageManifest | None,
) -> StorageManifest:
    dependencies = _dependencies()
    if settings.contains_provider_credential(settings.llm_base_url):
        raise StorageError("Base URL must not contain provider credentials")
    manifest = StorageManifest(
        run_id=previous.run_id if previous else uuid4(),
        started_at=previous.started_at if previous else datetime.now(UTC).isoformat(),
        dataset_name=dataset.name,
        dataset_version=dataset.version,
        dataset_hash=dataset_fingerprint(dataset),
        dataset_file_hash=hashlib.sha256(dataset_file.read_bytes()).hexdigest(),
        case_ids=tuple(
            case.case_id
            for case in dataset.cases
            if case.case_id in {*context.executed_case_ids, *context.skipped_case_ids}
        ),
        configuration_hash=hashlib.sha256(
            _json_bytes(context.configuration.model_dump(mode="json"))
        ).hexdigest(),
        code_hash=_source_hash(),
        dependency_hash=hashlib.sha256(_json_bytes(dependencies)).hexdigest(),
        dependency_versions=dependencies,
        provider=settings.llm_provider,
        model=settings.llm_model,
        git_head=_git_head(),
        evaluator_version=EVALUATOR_VERSION,
        assertion_lexicon_version=ASSERTION_LEXICON_VERSION,
        prompt_versions=context.report_manifest.prompt_versions,
        base_url=settings.llm_base_url,
        timeout_seconds=settings.evaluation_llm_timeout_seconds,
        max_attempts=max(1, min(get_settings().llm_max_attempts, 3)),
        temperature=settings.llm_temperature,
        report_context_hash=hashlib.sha256(
            _json_bytes(context.model_dump(mode="json"))
        ).hexdigest(),
    )
    if settings.contains_provider_credential(
        _json_bytes(context.model_dump(mode="json")).decode()
    ) or settings.contains_provider_credential(manifest.model_dump_json()):
        raise StorageError("Run metadata must not contain provider credentials")
    return manifest


def run_durable_evaluation(
    dataset: EvaluationDataset,
    configuration: EvaluationConfiguration,
    settings: Settings,
    output_dir: Path,
    *,
    dataset_file: Path,
    run_id: UUID | None = None,
    finalize_only: bool = False,
    client_factory: Callable[[Settings], LlmClient] = create_opt_in_llm_client,
    judge: SemanticJudge | None = None,
) -> EvaluationRunReport:
    """Create or explicitly resume one frozen run, then reconstruct and publish it.

    No client is constructed for offline finalization or for an already complete
    checkpoint population. A detected scoring/persistence failure propagates;
    the current case remains unresolved and no subsequent case is processed.
    """
    if finalize_only:
        if run_id is None:
            raise StorageError("Offline finalization requires an existing run identity")
        return reconstruct_durable_evaluation(output_dir, run_id, dataset_file=dataset_file)
    refusal = live_llm_refusal(settings)
    if refusal is not None:
        raise EvaluationError(refusal)
    previous = CaseOutcomeStore.read_manifest(output_dir / str(run_id)) if run_id else None
    configuration = EvaluationConfiguration.model_validate_json(configuration.model_dump_json())
    dataset = EvaluationDataset.model_validate_json(dataset.model_dump_json())
    settings = settings.model_copy(deep=True)
    context = ReportContext(
        configuration=configuration,
        report_manifest=manifest_from_settings(
            settings, live_llm=True, ranking_source="live_documentation_agent"
        ),
        requested_count=len(dataset.cases),
        executed_case_ids=tuple(case.case_id for case in documentation_agent_cases(dataset)),
        skipped_case_ids=tuple(case.case_id for case in skipped_live_cases(dataset)),
        judge_label=f"{judge.model_name} {judge.prompt_version}" if judge else None,
    )
    manifest = _manifest(dataset, settings, context, dataset_file, previous)
    with CaseOutcomeStore.open(output_dir, manifest) as store:
        context_path = store.directory / "report-context.json"
        context_bytes = _json_bytes(context.model_dump(mode="json"))
        if context_path.exists():
            if context_path.read_bytes() != context_bytes:
                raise StorageError("Frozen report context mismatch")
        else:
            if previous is not None:
                raise StorageError("Existing run is missing its frozen report context")
            write_atomic_artifact(context_path, context_bytes)
        if store.pending_case_ids:
            client = client_factory(settings)
            report = run_live_documentation_evaluation(
                dataset, client, configuration, settings, judge=judge, store=store
            )
        else:
            report = reconstruct_live_report(
                dataset,
                configuration,
                context.report_manifest,
                store,
                judge_label=context.judge_label,
            )
        publish_durable_reports(report, output_dir, store)
        return report


def reconstruct_durable_evaluation(
    output_dir: Path, run_id: UUID, *, dataset_file: Path | None = None
) -> EvaluationRunReport:
    """Reconstruct frozen outcomes without loading ambient settings or a client.

    Journal/anchor disagreement requires manual review, never case replay. A
    complete line not reflected in the anchor is not evidence of acknowledgment.
    """
    directory = output_dir / str(run_id)
    try:
        manifest = CaseOutcomeStore.read_manifest(directory)
        context_bytes = (directory / "report-context.json").read_bytes()
        context = ReportContext.model_validate_json(context_bytes)
        dependencies = _dependencies()
        if (
            manifest.run_id != run_id
            or hashlib.sha256(context_bytes).hexdigest() != manifest.report_context_hash
            or manifest.code_hash != _source_hash()
            or manifest.dependency_versions != dependencies
            or manifest.dependency_hash != hashlib.sha256(_json_bytes(dependencies)).hexdigest()
            or manifest.evaluator_version != EVALUATOR_VERSION
            or manifest.assertion_lexicon_version != ASSERTION_LEXICON_VERSION
            or manifest.prompt_versions != context.report_manifest.prompt_versions
            or manifest.provider != context.report_manifest.llm_provider
            or manifest.model != context.report_manifest.llm_model
            or not context.report_manifest.live_llm
            or context.report_manifest.ranking_source != "live_documentation_agent"
            or manifest.configuration_hash
            != hashlib.sha256(
                _json_bytes(context.configuration.model_dump(mode="json"))
            ).hexdigest()
        ):
            raise StorageError("Frozen reconstruction contract mismatch")
        source = dataset_file or dataset_path(manifest.dataset_name, manifest.dataset_version)
        if hashlib.sha256(source.read_bytes()).hexdigest() != manifest.dataset_file_hash:
            raise StorageError("Frozen dataset file mismatch")
        dataset = load_dataset(source)
        if (
            dataset.name != manifest.dataset_name
            or dataset.version != manifest.dataset_version
            or dataset_fingerprint(dataset) != manifest.dataset_hash
            or context.requested_count != len(dataset.cases)
            or context.executed_case_ids
            != tuple(case.case_id for case in documentation_agent_cases(dataset))
            or context.skipped_case_ids
            != tuple(case.case_id for case in skipped_live_cases(dataset))
            or manifest.case_ids
            != tuple(
                case.case_id
                for case in dataset.cases
                if case.case_id in {*context.executed_case_ids, *context.skipped_case_ids}
            )
        ):
            raise StorageError("Frozen selected-case population mismatch")
        with CaseOutcomeStore.open(output_dir, manifest, recover=False) as store:
            report = reconstruct_live_report(
                dataset,
                context.configuration,
                context.report_manifest,
                store,
                judge_label=context.judge_label,
            )
            publish_durable_reports(report, output_dir, store)
            return report
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise StorageError(
            "Invalid offline reconstruction evidence; manual review required"
        ) from exc
