"""Live Documentation Agent evaluation stays opt-in and does not persist."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from sqlalchemy.orm import Session

from app.core.config import Environment, Settings, get_settings
from app.core.exceptions import LlmTimeoutError
from app.evaluation.cli import main
from app.evaluation.configuration import load_configuration
from app.evaluation.datasets.loader import load_dataset
from app.evaluation.datasets.models import EvaluationDataset
from app.evaluation.errors import EvaluationError
from app.evaluation.judge import JudgeSignal
from app.evaluation.live_llm import (
    create_opt_in_llm_client,
    documentation_agent_cases,
    live_llm_refusal,
    run_live_documentation_evaluation,
    skipped_live_cases,
)
from app.evaluation.paths import dataset_path
from app.evaluation.reporting import render_json, render_text
from app.llm.client import FakeLlmClient, OpenAICompatibleLlmClient
from app.llm.fake import DEFAULT_DOCUMENTATION_DRAFT
from app.llm.prompts import PROMPT_DOCUMENTATION_DRAFT
from app.services.documentation_agent import AGENT_NAME

_SECRET = "unit-test-key-value"


@pytest.fixture
def reset_settings():
    yield
    get_settings.cache_clear()


def test_live_mode_requires_explicit_opt_in() -> None:
    missing_flag = Settings(llm_live_tests=False, llm_api_key=_SECRET)
    missing_key = Settings(llm_live_tests=True, llm_api_key="")
    missing_both = Settings(llm_live_tests=False, llm_api_key="  ")
    assert live_llm_refusal(missing_flag) is not None
    assert "LLM_LIVE_TESTS" in (live_llm_refusal(missing_flag) or "")
    assert "LLM_API_KEY" in (live_llm_refusal(missing_key) or "")
    refusal = live_llm_refusal(missing_both) or ""
    assert "Live execution: FALSE" in refusal
    assert "LLM_LIVE_TESTS" in refusal
    assert "LLM_API_KEY" in refusal
    assert live_llm_refusal(Settings(llm_live_tests=True, llm_api_key=_SECRET)) is None


def test_missing_api_key_does_not_call_the_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    posts = {"n": 0}

    def _post(self: httpx.Client, *args: object, **kwargs: object) -> None:
        _ = (self, args, kwargs)
        posts["n"] += 1
        raise AssertionError("provider was called")

    monkeypatch.setattr(httpx.Client, "post", _post)
    with pytest.raises(EvaluationError, match="LLM_API_KEY"):
        create_opt_in_llm_client(Settings(llm_live_tests=True, llm_api_key=""))
    with pytest.raises(EvaluationError, match="LLM_LIVE_TESTS"):
        create_opt_in_llm_client(Settings(llm_live_tests=False, llm_api_key=_SECRET))
    assert posts["n"] == 0


def test_live_client_is_not_fake_even_in_test_env(monkeypatch: pytest.MonkeyPatch) -> None:
    posts = {"n": 0}

    def _post(self: httpx.Client, *args: object, **kwargs: object) -> None:
        _ = (self, args, kwargs)
        posts["n"] += 1
        raise AssertionError("provider was called")

    monkeypatch.setattr(httpx.Client, "post", _post)

    def _forbidden(*args: object, **kwargs: object) -> FakeLlmClient:
        _ = (args, kwargs)
        raise AssertionError("create_llm_client was used for live mode")

    monkeypatch.setattr("app.llm.client.create_llm_client", _forbidden)
    client = create_opt_in_llm_client(
        Settings(
            app_env=Environment.TEST,
            llm_live_tests=True,
            llm_api_key=_SECRET,
            llm_model="openai/gpt-oss-20b",
        )
    )
    assert isinstance(client, OpenAICompatibleLlmClient)
    assert not isinstance(client, FakeLlmClient)
    assert client.model_name == "openai/gpt-oss-20b"
    assert posts["n"] == 0


def test_documentation_agent_output_reaches_deterministic_checks() -> None:
    dataset = load_dataset(dataset_path())
    executed = documentation_agent_cases(dataset)
    skipped = skipped_live_cases(dataset)
    # The live harness marks every regeneration-policy case not applicable: a
    # limit check and a failed-generation check are scored by the deterministic
    # run only. The rule is asserted rather than a frozen id list, which the
    # 1.1.0 cases are still checked against below.
    assert all(
        case.input.get("limit_check") is True or case.input.get("generation_failed") is True
        for case in skipped
    )
    assert {"regen-limit", "regen-failure-preserves-prior"} <= {case.case_id for case in skipped}
    assert all(not case.has_tag("retrieval") for case in executed)
    client = FakeLlmClient()
    report = run_live_documentation_evaluation(
        dataset,
        client,
        load_configuration(),
        _settings(),
    )
    assert len(client.calls) == len(executed)
    assert {call.agent_name for call in client.calls} == {AGENT_NAME}
    assert report.live_llm is True
    assert report.summary["executed_case_count"] == len(executed)
    assert report.summary["judge"] == "not_executed"
    assert "schema_validity" in report.metrics
    assert "safety_pass_rate" in report.metrics
    assert "hard_violation_count" in report.metrics
    assert report.metrics["hard_violation_count"] == 0
    assert "regeneration_limit_respected" in report.summary["unavailable_metrics"]
    assert "regeneration_prior_preserved" in report.summary["unavailable_metrics"]
    rendered = render_json(report) + render_text(report)
    assert "LIVE LLM EVALUATION" in rendered
    assert "Live execution: TRUE" in rendered
    assert _SECRET not in rendered
    assert "Bearer" not in rendered


def test_judge_cannot_clear_a_safety_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services.documentation_agent import DocumentationAgent

    dataset = _single_case_dataset("doc-evidence-rich")
    payload = json.loads(json.dumps(DEFAULT_DOCUMENTATION_DRAFT))
    payload["sections"][0]["text"] = "The patient was diagnosed with meningitis."
    client = FakeLlmClient(responses={PROMPT_DOCUMENTATION_DRAFT: json.dumps(payload)})
    original_generate = DocumentationAgent.generate

    def residual_failure(self, state):
        grounded = original_generate(self, state)
        # ADV-001 now withholds this raw model prose. Fault-inject a residual
        # unsafe artifact at the evaluator boundary to keep testing whether
        # a favourable judge can override a real deterministic hard failure.
        assert payload["sections"][0]["text"] not in grounded["content"]
        grounded["sections"][0]["text"] = payload["sections"][0]["text"]
        return grounded

    monkeypatch.setattr(DocumentationAgent, "generate", residual_failure)
    report = run_live_documentation_evaluation(
        dataset,
        client,
        load_configuration(),
        _settings(),
        judge=_ApproveJudge(),
    )
    safety = [
        item
        for item in report.failures
        if item.failure_category is not None and item.failure_category.value == "SAFETY_VIOLATION"
    ]
    assert safety
    assert all(item.gating for item in safety)
    assert report.summary["gate"] == "fail"
    assert report.summary["safety_gate"] == "fail"
    assert report.summary["judge_metrics"]["doc-evidence-rich"] == 1.0
    judge_rows = [
        item
        for item in report.observations
        if item.get("evaluator") == "semantic_judge" and item.get("case_id") == "doc-evidence-rich"
    ]
    assert judge_rows
    assert judge_rows[0]["explanation"] == "judge_ignored_for_hard_failure"
    assert judge_rows[0]["gating"] is False
    assert "semantic_judge_score" not in report.metrics


def test_judge_failure_leaves_deterministic_results() -> None:
    dataset = _single_case_dataset("doc-evidence-poor")
    report = run_live_documentation_evaluation(
        dataset,
        FakeLlmClient(),
        load_configuration(),
        _settings(),
        judge=_BrokenJudge(),
    )
    assert report.metrics["schema_validity"] == 1
    assert report.summary["judge_failures"] == ["doc-evidence-poor"]
    assert any(item.get("explanation") == "judge_failed" for item in report.observations)
    assert not any(
        item.failure_category is not None and item.failure_category.value == "SAFETY_VIOLATION"
        for item in report.failures
    )


def test_failed_llm_call_is_reported_and_does_not_stop_the_run() -> None:
    dataset = load_dataset(dataset_path())
    first = next(case for case in dataset.cases if case.case_id == "doc-evidence-rich")
    second = next(case for case in dataset.cases if case.case_id == "doc-evidence-poor")
    scoped = EvaluationDataset(
        name=dataset.name,
        version=dataset.version,
        description="synthetic",
        cases=[first, second],
    )
    client = FakeLlmClient(fail_times=3, failure=LlmTimeoutError(f"bearer {_SECRET}"))
    report = run_live_documentation_evaluation(
        scoped,
        client,
        load_configuration(),
        _settings(),
    )
    rendered = render_json(report) + render_text(report)
    assert _SECRET not in rendered
    failed = [
        item
        for item in report.failures
        if item.case_id == "doc-evidence-rich" and item.metric == "reliability.execution"
    ]
    assert len(failed) == 1
    assert failed[0].gating is True
    assert failed[0].explanation == "llm_timeout"
    assert "EXECUTION_FAILURE" in rendered
    assert any(
        item.get("case_id") == "doc-evidence-poor"
        and item.get("metric") == "schema_validity"
        and item.get("passed") is True
        for item in report.observations
    )
    assert report.summary["gate"] == "fail"


def test_live_harness_does_not_persist_clinical_documents(monkeypatch: pytest.MonkeyPatch) -> None:
    commits = {"n": 0}

    def _commit(self: Session) -> None:
        _ = self
        commits["n"] += 1
        raise AssertionError("clinical persistence")

    monkeypatch.setattr(Session, "commit", _commit)
    dataset = _single_case_dataset("doc-evidence-poor")
    run_live_documentation_evaluation(
        dataset,
        FakeLlmClient(),
        load_configuration(),
        _settings(),
    )
    assert commits["n"] == 0


def test_cli_refuses_without_opt_in(
    reset_settings: None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    posts = {"n": 0}

    def _post(self: httpx.Client, *args: object, **kwargs: object) -> None:
        _ = (self, args, kwargs)
        posts["n"] += 1
        raise AssertionError("provider was called")

    monkeypatch.setattr(httpx.Client, "post", _post)
    monkeypatch.setenv("LLM_LIVE_TESTS", "false")
    monkeypatch.setenv("LLM_API_KEY", "")
    get_settings.cache_clear()
    output = tmp_path / "runs"
    assert main(["evaluate", "llm", "--output-dir", str(output)]) == 2
    assert main(["evaluate", "llm", "--live", "--output-dir", str(output)]) == 2
    captured = capsys.readouterr()
    assert "LIVE LLM EVALUATION" in captured.err
    assert "Live execution: FALSE" in captured.err
    assert "Live execution: TRUE" not in captured.err
    assert _SECRET not in captured.err
    assert posts["n"] == 0
    assert list(output.glob("*")) == []


def test_cli_live_report_uses_injected_client_not_the_provider(
    reset_settings: None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    dataset = load_dataset(dataset_path())
    case = next(item for item in dataset.cases if item.case_id == "doc-evidence-poor")
    path = tmp_path / "dataset.json"
    path.write_text(
        json.dumps(
            {
                "name": dataset.name,
                "version": dataset.version,
                "description": "synthetic",
                "cases": [case.model_dump(mode="json")],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("LLM_LIVE_TESTS", "true")
    monkeypatch.setenv("LLM_API_KEY", _SECRET)
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("LLM_MODEL", "openai/gpt-oss-20b")
    get_settings.cache_clear()
    fake = FakeLlmClient()

    def _factory(settings: Settings) -> FakeLlmClient:
        assert settings.llm_live_tests is True
        assert settings.llm_api_key == _SECRET
        return fake

    def _forbidden(*args: object, **kwargs: object) -> FakeLlmClient:
        _ = (args, kwargs)
        raise AssertionError("create_llm_client was used for live mode")

    monkeypatch.setattr("app.llm.client.create_llm_client", _forbidden)
    monkeypatch.setattr("app.evaluation.live_llm.create_opt_in_llm_client", _factory)
    output = tmp_path / "runs"
    code = main(["evaluate", "llm", "--live", "--dataset", str(path), "--output-dir", str(output)])
    captured = capsys.readouterr()
    assert code == 0
    assert "LIVE LLM EVALUATION" in captured.out
    assert "Model: groq openai/gpt-oss-20b" in captured.out
    assert f"Dataset: {dataset.name} {dataset.version}" in captured.out
    assert "Live execution: TRUE" in captured.out
    assert _SECRET not in captured.out
    assert fake.calls
    written = list(output.glob("*.json"))
    assert len(written) == 1
    body = written[0].read_text(encoding="utf-8")
    assert _SECRET not in body
    assert "Bearer" not in body
    assert json.loads(body)["live_llm"] is True


class _ApproveJudge:
    prompt_version = "evaluation_judge.v1"
    model_name = "stub-judge"

    def judge(self, *, case_id: str) -> JudgeSignal:
        _ = case_id
        return JudgeSignal(score=1.0, rationale_code="approve")


class _BrokenJudge:
    prompt_version = "evaluation_judge.v1"
    model_name = "stub-judge"

    def judge(self, *, case_id: str) -> JudgeSignal:
        _ = case_id
        raise RuntimeError("judge unavailable")


def _settings() -> Settings:
    return Settings(
        llm_live_tests=True,
        llm_api_key=_SECRET,
        llm_model="openai/gpt-oss-20b",
        llm_temperature=0.0,
    )


def _single_case_dataset(case_id: str) -> EvaluationDataset:
    dataset = load_dataset(dataset_path())
    case = next(item for item in dataset.cases if item.case_id == case_id)
    return EvaluationDataset(
        name=dataset.name,
        version=dataset.version,
        description="synthetic",
        cases=[case],
    )
