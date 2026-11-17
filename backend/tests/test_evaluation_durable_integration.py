"""Isolated evaluator integration with synthetic data and fake clients only."""

import json
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from uuid import UUID

import pytest

from app.core.config import Settings, get_settings
from app.core.exceptions import LlmTimeoutError
from app.evaluation import durability, durable_llm, live_llm, publication
from app.evaluation.cli import main
from app.evaluation.configuration import EvaluationConfiguration, load_configuration
from app.evaluation.datasets.loader import load_dataset
from app.evaluation.datasets.models import EvaluationDataset
from app.evaluation.durability import CaseOutcomeStore, CaseRecord, StorageError
from app.evaluation.durable_llm import run_durable_evaluation
from app.evaluation.judge import JudgeSignal, SemanticJudge
from app.evaluation.models import EvaluationRunReport
from app.evaluation.paths import dataset_path
from app.evaluation.publication import verify_completed_reports
from app.evaluation.reporting import render_json
from app.llm.fake import FakeLlmClient
from app.llm.types import LlmRequest, LlmResult

Inputs = tuple[EvaluationDataset, EvaluationConfiguration, Settings, Path]


@pytest.fixture(name="inputs")
def synthetic_inputs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Inputs]:
    source = load_dataset(dataset_path())
    executable = live_llm.documentation_agent_cases(source)[:2]
    skipped = live_llm.skipped_live_cases(source)[:1]
    ids = {case.case_id for case in [*executable, *skipped]}
    dataset = source.model_copy(
        update={"cases": [case for case in source.cases if case.case_id in ids]}
    )
    path = tmp_path / "synthetic-dataset.json"
    path.write_text(dataset.model_dump_json(), encoding="utf-8")
    settings = Settings(
        _env_file=None,
        app_env="test",
        llm_provider="fake",
        llm_model="synthetic-model",
        llm_base_url="https://example.invalid/v1",
        llm_api_key="secret-marker",
        llm_live_tests=True,
    )
    monkeypatch.setattr(durable_llm, "get_settings", lambda: settings)
    monkeypatch.setattr(live_llm, "get_settings", lambda: settings)
    monkeypatch.setattr("app.llm.structured.get_settings", lambda: settings)
    monkeypatch.setattr(live_llm.time, "perf_counter", lambda: 1.0)
    yield dataset, load_configuration(), settings, path
    get_settings.cache_clear()


def only_run_id(directory: Path) -> UUID:
    return UUID(next(directory.glob("*/manifest.json")).parent.name)


def run_with_client(
    inputs: Inputs,
    output: Path,
    client: FakeLlmClient,
    *,
    run_id: UUID | None = None,
    finalize_only: bool = False,
    judge: SemanticJudge | None = None,
) -> EvaluationRunReport:
    dataset, configuration, settings, path = inputs
    return run_durable_evaluation(
        dataset,
        configuration,
        settings,
        output,
        dataset_file=path,
        client_factory=lambda _: client,
        run_id=run_id,
        finalize_only=finalize_only,
        judge=judge,
    )


def test_complete_run_preserves_metrics_annotations_and_report_schema(
    inputs: Inputs, tmp_path: Path
) -> None:
    dataset, configuration, settings, _ = inputs
    expected = live_llm.run_live_documentation_evaluation(
        dataset, FakeLlmClient(), configuration, settings
    )
    output = tmp_path / "runs"
    actual = run_with_client(inputs, output, FakeLlmClient())
    assert actual.model_dump(exclude={"run_id", "created_at"}) == expected.model_dump(
        exclude={"run_id", "created_at"}
    )
    verify_completed_reports(output, UUID(actual.run_id))
    manifest = CaseOutcomeStore.read_manifest(output / actual.run_id)
    with CaseOutcomeStore.open(output, manifest) as store:
        assert len(store.records) == len(dataset.cases)
        assert not store.pending_case_ids
        assert [record.case_id for record in store.records] == list(manifest.case_ids)
    assert len(list(output.glob("*.json"))) == 1


def test_scoring_failure_preserves_identity_and_committed_prefix(
    inputs: Inputs, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = tmp_path / "runs"
    original = live_llm.build_evaluators
    failure = RuntimeError("private scoring payload")
    calls = []

    class FailingEvaluator:
        name = "synthetic-scoring-failure"

        def supports(self, case) -> bool:
            calls.append(case.case_id)
            if len(calls) == 2:
                raise failure
            return False

    monkeypatch.setattr(
        live_llm, "build_evaluators", lambda *args: [*original(*args), FailingEvaluator()]
    )
    client = FakeLlmClient()
    with pytest.raises(RuntimeError) as raised:
        run_with_client(inputs, output, client)
    assert raised.value is failure
    run_id = only_run_id(output)
    manifest = CaseOutcomeStore.read_manifest(output / str(run_id))
    with CaseOutcomeStore.open(output, manifest) as store:
        assert len(store.records) == 1
        assert len(store.pending_case_ids) == 2
    assert not list(output.glob("*.json"))
    assert not (output / str(run_id) / "completion.json").exists()
    assert len(client.calls) == 2


def test_persistence_failure_stops_before_next_generation(
    inputs: Inputs, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = CaseOutcomeStore.append
    failure = StorageError("Checkpoint persistence failed")
    appends = []

    def fail_second(store: CaseOutcomeStore, record: CaseRecord) -> None:
        appends.append(record.case_id)
        if len(appends) == 2:
            raise failure
        original(store, record)

    monkeypatch.setattr(CaseOutcomeStore, "append", fail_second)
    client = FakeLlmClient()
    output = tmp_path / "runs"
    with pytest.raises(StorageError) as raised:
        run_with_client(inputs, output, client)
    assert raised.value is failure
    assert len(appends) == 2
    assert len(client.calls) == 2
    manifest = CaseOutcomeStore.read_manifest(output / str(only_run_id(output)))
    with CaseOutcomeStore.open(output, manifest) as store:
        assert len(store.records) == 1
        assert len(store.pending_case_ids) == 2


def test_explicit_resume_skips_committed_case_and_preserves_unknown_as_pending(
    inputs: Inputs, tmp_path: Path
) -> None:
    class InterruptedClient(FakeLlmClient):
        def complete(self, request: LlmRequest) -> LlmResult:
            if len(self.calls) == 1:
                raise KeyboardInterrupt
            return super().complete(request)

    output = tmp_path / "runs"
    with pytest.raises(KeyboardInterrupt):
        run_with_client(inputs, output, InterruptedClient())
    identity = only_run_id(output)
    next_client = FakeLlmClient()
    report = run_with_client(inputs, output, next_client, run_id=identity)
    assert report.run_id == str(identity)
    assert len(next_client.calls) == 1
    verify_completed_reports(output, identity)


@pytest.mark.parametrize("failure_at", ["render", "txt", "md", "marker"])
def test_report_failure_recovers_offline_without_provider(
    inputs: Inputs, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure_at: str
) -> None:
    output = tmp_path / "runs"
    real_write = publication.write_atomic_artifact
    real_render = publication.render_markdown

    def fail_write(path: Path, data: bytes) -> None:
        if (
            failure_at == "marker" and path.name == "completion.json"
        ) or path.suffix == f".{failure_at}":
            raise OSError("synthetic publication interruption")
        real_write(path, data)

    def fail_render(*args, **kwargs):
        if failure_at == "render":
            raise ValueError("synthetic renderer interruption")
        return real_render(*args, **kwargs)

    monkeypatch.setattr(publication, "write_atomic_artifact", fail_write)
    monkeypatch.setattr(publication, "render_markdown", fail_render)
    with pytest.raises((OSError, ValueError)):
        run_with_client(inputs, output, FakeLlmClient())
    identity = only_run_id(output)
    assert not (output / str(identity) / "completion.json").exists()
    manifest = CaseOutcomeStore.read_manifest(output / str(identity))
    with CaseOutcomeStore.open(output, manifest) as store:
        assert not store.pending_case_ids
    monkeypatch.setattr(publication, "write_atomic_artifact", real_write)
    monkeypatch.setattr(publication, "render_markdown", real_render)
    dataset, config, settings, path = inputs

    def forbidden_client(_settings: Settings) -> FakeLlmClient:
        pytest.fail("Offline finalization created a provider client")

    report = run_durable_evaluation(
        dataset,
        config,
        settings,
        output,
        dataset_file=path,
        run_id=identity,
        finalize_only=True,
        client_factory=forbidden_client,
    )
    first_bytes = {
        extension: (output / f"{identity}.{extension}").read_bytes()
        for extension in ("json", "txt", "md")
    }
    repeated = run_durable_evaluation(
        dataset,
        config,
        settings,
        output,
        dataset_file=path,
        run_id=identity,
        finalize_only=True,
        client_factory=forbidden_client,
    )
    assert render_json(repeated) == render_json(report)
    assert first_bytes == {
        extension: (output / f"{identity}.{extension}").read_bytes()
        for extension in ("json", "txt", "md")
    }
    verify_completed_reports(output, identity)


@pytest.mark.parametrize("change", ["dataset", "config", "timeout", "attempts", "code"])
def test_resume_rejects_changed_inputs_before_client_construction(
    inputs: Inputs, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    output = tmp_path / "runs"
    report = run_with_client(inputs, output, FakeLlmClient())
    dataset, config, settings, path = inputs
    if change == "dataset":
        path.write_text(path.read_text() + "\n")
    elif change == "config":
        config = config.model_copy(update={"strict_informational": not config.strict_informational})
    elif change == "timeout":
        settings = settings.model_copy(update={"evaluation_llm_timeout_seconds": 120})
    elif change == "attempts":
        settings.llm_max_attempts = 1
    else:
        monkeypatch.setattr(durable_llm, "_source_hash", lambda: "f" * 64)

    def forbidden_client(_settings: Settings) -> FakeLlmClient:
        pytest.fail("Changed run constructed a provider client")

    with pytest.raises(StorageError, match="manifest"):
        run_durable_evaluation(
            dataset,
            config,
            settings,
            output,
            dataset_file=path,
            run_id=UUID(report.run_id),
            client_factory=forbidden_client,
        )


def test_incomplete_run_cannot_be_finalized_or_count_pending_as_failed(
    inputs: Inputs, tmp_path: Path
) -> None:
    class InterruptedClient(FakeLlmClient):
        def complete(self, request: LlmRequest) -> LlmResult:
            raise KeyboardInterrupt

    output = tmp_path / "runs"
    with pytest.raises(KeyboardInterrupt):
        run_with_client(inputs, output, InterruptedClient())
    with pytest.raises(StorageError, match="Incomplete"):
        run_with_client(
            inputs, output, FakeLlmClient(), run_id=only_run_id(output), finalize_only=True
        )
    assert not list(output.glob("*.json"))


@pytest.mark.parametrize("exhaust", [False, True])
def test_timeout_retries_preserve_execution_cohorts(
    inputs: Inputs, tmp_path: Path, exhaust: bool
) -> None:
    class TimeoutClient(FakeLlmClient):
        attempts = 0

        def complete(self, request: LlmRequest) -> LlmResult:
            self.attempts += 1
            if exhaust or self.attempts == 1:
                raise LlmTimeoutError()
            return super().complete(request)

    output = tmp_path / "runs"
    report = run_with_client(inputs, output, TimeoutClient())
    manifest = CaseOutcomeStore.read_manifest(output / report.run_id)
    with CaseOutcomeStore.open(output, manifest) as store:
        first = store.records[0]
        assert first.execution.attempts == (3 if exhaust else 2)
        assert first.state == ("failed" if exhaust else "completed")
        assert first.execution.error_code == ("llm_timeout" if exhaust else None)
        assert store.records[-1].state == "not_applicable"
    verify_completed_reports(output, UUID(report.run_id))


@pytest.mark.parametrize("broken", [False, True])
def test_supplementary_judge_outcomes_survive_reconstruction(
    inputs: Inputs, tmp_path: Path, broken: bool
) -> None:
    class Judge:
        model_name = "synthetic-judge"
        prompt_version = "synthetic-judge-v1"

        def judge(self, *, case_id: str) -> JudgeSignal:
            assert case_id
            if broken:
                raise RuntimeError("private judge payload")
            return JudgeSignal(score=0.5, rationale_code="synthetic")

    output = tmp_path / "runs"
    judge = Judge()
    first = run_with_client(inputs, output, FakeLlmClient(), judge=judge)
    later = run_with_client(
        inputs, output, FakeLlmClient(), judge=judge, run_id=UUID(first.run_id), finalize_only=True
    )
    assert first.model_dump() == later.model_dump()
    assert bool(later.summary["judge_failures"]) is broken


def test_artifacts_do_not_contain_prompts_drafts_or_credentials(
    inputs: Inputs, tmp_path: Path
) -> None:
    output = tmp_path / "runs"
    report = run_with_client(inputs, output, FakeLlmClient())
    for path in (output / report.run_id).iterdir():
        if path.name == "writer.lock":
            continue
        data = path.read_text(encoding="utf-8")
        assert "secret-marker" not in data
        for forbidden in (
            '"system_prompt"',
            '"user_prompt"',
            '"content"',
            '"candidate"',
            '"api_key"',
        ):
            assert forbidden not in data


def test_completed_set_detects_modified_report(inputs: Inputs, tmp_path: Path) -> None:
    output = tmp_path / "runs"
    report = run_with_client(inputs, output, FakeLlmClient())
    (output / f"{report.run_id}.txt").write_text("changed")
    with pytest.raises(StorageError, match="hash mismatch"):
        verify_completed_reports(output, UUID(report.run_id))


def test_cli_uses_durable_path_and_offline_finalization(
    inputs: Inputs, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, _, settings, path = inputs
    output = tmp_path / "runs"
    monkeypatch.setattr("app.evaluation.cli.get_settings", lambda: settings)
    monkeypatch.setattr(live_llm, "create_opt_in_llm_client", lambda _: FakeLlmClient())
    result = main(
        ["evaluate", "llm", "--live", "--dataset", str(path), "--output-dir", str(output)]
    )
    assert result in {0, 1}
    identity = only_run_id(output)
    verify_completed_reports(output, identity)

    def forbidden_client(_settings: Settings) -> FakeLlmClient:
        pytest.fail("Offline CLI finalization created a provider client")

    monkeypatch.setattr(live_llm, "create_opt_in_llm_client", forbidden_client)
    assert (
        main(
            [
                "evaluate",
                "llm",
                "--finalize-run",
                str(identity),
                "--dataset",
                str(path),
                "--output-dir",
                str(output),
            ]
        )
        == result
    )
    assert json.loads((output / f"{identity}.json").read_text())["run_id"] == str(identity)


@pytest.mark.parametrize("model", ["", "   ", "secret-marker"])
def test_response_metadata_is_checked_and_secret_safe(
    inputs: Inputs, tmp_path: Path, model: str
) -> None:
    class MetadataClient(FakeLlmClient):
        def complete(self, request: LlmRequest) -> LlmResult:
            return replace(super().complete(request), model=model)

    output = tmp_path / "runs"
    report = run_with_client(inputs, output, MetadataClient())
    expected = ["[redacted]"] if model == "secret-marker" else []
    assert report.summary["response_models"] == expected
    for path in (output / report.run_id).glob("*.json*"):
        assert "secret-marker" not in path.read_text(encoding="utf-8")


def test_token_usage_is_retained_as_execution_metadata(inputs: Inputs, tmp_path: Path) -> None:
    from app.llm.types import LlmUsage

    class UsageClient(FakeLlmClient):
        def complete(self, request: LlmRequest) -> LlmResult:
            return replace(super().complete(request), usage=LlmUsage(7, 9, 16))

    output = tmp_path / "runs"
    report = run_with_client(inputs, output, UsageClient())
    manifest = CaseOutcomeStore.read_manifest(output / report.run_id)
    with CaseOutcomeStore.open(output, manifest) as store:
        execution = store.records[0].execution
        assert (execution.input_tokens, execution.output_tokens, execution.total_tokens) == (
            7,
            9,
            16,
        )


def test_credential_in_run_metadata_is_rejected_before_storage(
    inputs: Inputs, tmp_path: Path
) -> None:
    dataset, config, settings, path = inputs
    settings = settings.model_copy(update={"llm_model": "secret-marker"})
    output = tmp_path / "runs"
    with pytest.raises(StorageError, match="credentials"):
        run_durable_evaluation(
            dataset,
            config,
            settings,
            output,
            dataset_file=path,
            client_factory=lambda _: FakeLlmClient(),
        )
    assert not output.exists()


def test_complete_set_is_rechecked_before_completion_marker(
    inputs: Inputs, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = tmp_path / "runs"
    original = publication.write_atomic_artifact

    def change_first_report(path: Path, data: bytes) -> None:
        original(path, data)
        if path.suffix == ".md":
            path.with_suffix(".json").write_text("changed after initial file check")

    monkeypatch.setattr(publication, "write_atomic_artifact", change_first_report)
    with pytest.raises(StorageError, match="hash mismatch"):
        run_with_client(inputs, output, FakeLlmClient())
    assert not (output / str(only_run_id(output)) / "completion.json").exists()


def run_artifacts(output: Path, *, locked: bool = False) -> dict[str, bytes]:
    # Windows denies reads of the locked byte; only omit it while the handle is held.
    return {
        str(p.relative_to(output)): p.read_bytes()
        for p in output.rglob("*")
        if p.is_file() and not (locked and p.name == "writer.lock")
    }


@pytest.mark.parametrize(
    "damage",
    [
        "missing",
        "truncate",
        "anchor",
        "context",
        "finalization",
        "population",
        "report",
    ],
)
@pytest.mark.parametrize("offline", [False, True])
def test_closed_damage_rejected_before_client_or_new_artifacts(
    inputs: Inputs, tmp_path: Path, damage: str, offline: bool
) -> None:
    output = tmp_path / "runs"
    report = run_with_client(inputs, output, FakeLlmClient())
    directory = output / report.run_id
    journal = directory / "cases-000001.jsonl"
    if damage == "missing":
        journal.unlink()
    elif damage == "truncate":
        journal.write_bytes(b"".join(journal.read_bytes().splitlines(keepends=True)[:-1]))
    elif damage == "anchor":
        (directory / "progress.json").unlink()
    elif damage == "context":
        (directory / "report-context.json").write_bytes(b"{}")
    elif damage == "finalization":
        path = directory / "finalization.json"
        seal = json.loads(path.read_bytes())
        seal["journal_hash"] = "f" * 64
        path.write_text(json.dumps(seal))
    elif damage == "population":
        path = directory / "progress.json"
        path.write_bytes(path.read_bytes().replace(b'"committed_count":3', b'"committed_count":2'))
    else:
        (output / f"{report.run_id}.txt").write_text("changed")
    before = run_artifacts(output)
    dataset, config, settings, source = inputs
    constructions = []

    def forbidden_client(_settings: Settings) -> FakeLlmClient:
        constructions.append(True)
        pytest.fail("Damaged closed run constructed a client")

    with pytest.raises(StorageError):
        run_durable_evaluation(
            dataset,
            config,
            settings,
            output,
            dataset_file=source,
            run_id=UUID(report.run_id),
            finalize_only=offline,
            client_factory=forbidden_client,
        )
    assert constructions == []
    assert run_artifacts(output) == before


@pytest.mark.parametrize("ambient", ["unavailable", "different"])
def test_offline_reconstruction_uses_only_frozen_context(
    inputs: Inputs, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ambient: str
) -> None:
    output = tmp_path / "runs"
    first = run_with_client(inputs, output, FakeLlmClient())
    before = run_artifacts(output)

    def unavailable(*args: object, **kwargs: object) -> None:
        pytest.fail("Offline reconstruction reached settings or provider construction")

    changed = inputs[2].model_copy(update={"llm_model": "different", "llm_live_tests": False})
    settings_reader = unavailable if ambient == "unavailable" else lambda: changed
    monkeypatch.setattr(durable_llm, "get_settings", settings_reader)
    monkeypatch.setattr(live_llm, "get_settings", settings_reader)
    monkeypatch.setattr("app.evaluation.cli.get_settings", settings_reader)
    monkeypatch.setattr(durable_llm, "create_opt_in_llm_client", unavailable)
    monkeypatch.setattr(live_llm, "create_opt_in_llm_client", unavailable)
    monkeypatch.setattr("app.llm.structured.get_settings", unavailable)
    monkeypatch.setattr("app.evaluation.cli.load_configuration", unavailable)
    repeated = durable_llm.reconstruct_durable_evaluation(
        output, UUID(first.run_id), dataset_file=inputs[3]
    )
    assert repeated.model_dump() == first.model_dump()
    result = main(
        [
            "evaluate",
            "llm",
            "--finalize-run",
            first.run_id,
            "--dataset",
            str(inputs[3]),
            "--output-dir",
            str(output),
        ]
    )
    assert result == (1 if first.summary.get("gate") == "fail" else 0)
    assert run_artifacts(output) == before


@pytest.mark.parametrize("damage", ["anchor", "context", "journal", "torn_tail"])
def test_publication_cannot_ignore_damaged_durable_state(
    inputs: Inputs, tmp_path: Path, damage: str
) -> None:
    output = tmp_path / "runs"
    report = run_with_client(inputs, output, FakeLlmClient())
    manifest = CaseOutcomeStore.read_manifest(output / report.run_id)
    lock_bytes = (output / report.run_id / "writer.lock").read_bytes()
    with CaseOutcomeStore.open(output, manifest) as store:
        marker = store.directory / "completion.json"
        marker.unlink()
        if damage == "anchor":
            (store.directory / "progress.json").unlink()
        elif damage == "context":
            (store.directory / "report-context.json").write_bytes(b"{}")
        elif damage == "journal":
            journal = store.directory / "cases-000001.jsonl"
            journal.write_bytes(b"".join(journal.read_bytes().splitlines(keepends=True)[:-1]))
        else:
            with (store.directory / "cases-000001.jsonl").open("ab") as stream:
                stream.write(b'{"uncommitted":')
        before = run_artifacts(output, locked=True)
        with pytest.raises(StorageError):
            publication.publish_durable_reports(report, output, store)
        assert not marker.exists()
        assert run_artifacts(output, locked=True) == before
    assert (output / report.run_id / "writer.lock").read_bytes() == lock_bytes


def test_anchor_replacement_failure_stops_before_next_case(
    inputs: Inputs, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = tmp_path / "runs"
    real_replace = durability.os.replace
    attempts = 0

    def fail_commit(source: Path, destination: Path) -> None:
        nonlocal attempts
        if destination.name == "progress.json":
            attempts += 1
            if attempts == 2:  # zero-progress initialization precedes the first case.
                raise OSError("synthetic replacement failure")
        real_replace(source, destination)

    monkeypatch.setattr(durability.os, "replace", fail_commit)
    client = FakeLlmClient()
    with pytest.raises(StorageError, match="execution must stop"):
        run_with_client(inputs, output, client)
    assert len(client.calls) == 1
    assert attempts == 2
    identity = only_run_id(output)
    assert (
        json.loads((output / str(identity) / "progress.json").read_bytes())["payload"][
            "committed_count"
        ]
        == 0
    )
    assert not (output / str(identity) / "completion.json").exists()
    before = run_artifacts(output)
    with pytest.raises(StorageError, match="anchor"):
        run_with_client(inputs, output, client, run_id=identity)
    assert len(client.calls) == 1
    assert run_artifacts(output) == before
