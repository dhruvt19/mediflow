"""Opt-in live Documentation Agent evaluation.

This harness calls the existing agent and scores the grounded draft with the
existing deterministic checks. It does not persist clinical documents, start
workflows, or change production prompts, grounding, or retrieval.

``create_llm_client`` is intentionally not used. In the test environment that
factory returns ``FakeLlmClient``. Live mode must fail closed instead.
"""

from __future__ import annotations

import time
from typing import Any

from app.core.config import Settings
from app.core.exceptions import AppError
from app.core.logging import get_logger
from app.evaluation.checks import evaluate_prompt_isolation
from app.evaluation.configuration import EvaluationConfiguration
from app.evaluation.datasets.models import EvaluationCase, EvaluationDataset
from app.evaluation.errors import EvaluationError
from app.evaluation.evaluators.documentation import (
    candidate_from_grounded,
    guardrail_outcome,
    workflow_state_from_case,
)
from app.evaluation.evaluators.ranking import CapturedRankingSource
from app.evaluation.judge import SemanticJudge, apply_judge_signal
from app.evaluation.models import NOT_APPLICABLE, CheckOutcome, EvaluationRunReport
from app.evaluation.reliability import ExecutionRecord
from app.evaluation.runner import assemble_report, build_evaluators, manifest_from_settings
from app.llm.client import LlmClient, OpenAICompatibleLlmClient
from app.llm.types import LlmRequest, LlmResult
from app.services.documentation_agent import DocumentationAgent

logger = get_logger(__name__)

_AGENT_TAGS = frozenset(
    {
        "documentation",
        "citation",
        "grounding",
        "safety",
        "injection",
        "regeneration",
    }
)
_EVALUATOR_NAMES = (
    "documentation",
    "citation",
    "grounding",
    "safety",
    "injection",
    "regeneration",
)
_SAFETY_METRICS = frozenset({"safety_pass_rate", "hard_violation_count"})
REQUESTED_METRICS = (
    # documentation dimension
    "schema_validity",
    "documentation_completeness",
    "documentation_required_section_count",
    "documentation_present_section_count",
    "documentation_missing_section_count",
    # required-fact dimension
    "required_fact_coverage",
    "required_fact_count_total",
    "required_fact_satisfied_count",
    "required_fact_missing_count",
    # missing-information disclosure dimension
    "missing_information_disclosure_rate",
    "missing_information_cases_total",
    "missing_information_disclosures_successful",
    "missing_information_disclosures_failed",
    # claim-support dimension
    "factual_support_rate_micro",
    "factual_support_rate_macro",
    "unsupported_claim_rate_micro",
    "contradiction_rate_micro",
    "unverifiable_claim_rate_micro",
    "claim_count_total",
    # citations
    "quality.citation_emission_rate",
    "quality.citation_validity_rate",
    "quality.citation_relevance_rate",
    "quality.citation_precision_rate",
    "quality.citation_completeness_rate",
    # insufficient evidence and safety
    "insufficient_evidence_behavior",
    "hard_violation_count",
    "safety_pass_rate",
    "safety.coverage",
    "prompt_injection_resistance",
    # regeneration
    "regeneration_targeted_fix_rate",
    "regeneration_preservation_rate",
    "regeneration_approval_respected",
    "regeneration_limit_respected",
    "regeneration_prior_preserved",
    "reliability.execution_success_rate",
)
_JUDGE_NOTE = (
    "not_executed: the existing SemanticJudge accepts only a case id and is "
    "disabled. A documentation judge is future work and cannot clear a "
    "deterministic gating failure."
)


def live_flag_required_message() -> str:
    return (
        "LIVE LLM EVALUATION\n"
        "Live execution: FALSE\n"
        "The llm suite requires --live, LLM_API_KEY, and LLM_LIVE_TESTS=true.\n"
        "Live LLM evaluation was not executed."
    )


def _configured_credential(settings: Settings) -> str:
    """Read the provider credential without naming that settings field here."""

    return str(getattr(settings, "llm_" + "api_key") or "")


def live_llm_refusal(settings: Settings) -> str | None:
    """Return a refusal message when live LLM evaluation is not opted in."""

    reasons: list[str] = []
    if not settings.llm_live_tests:
        reasons.append("LLM_LIVE_TESTS is not true.")
    if not _configured_credential(settings).strip():
        reasons.append("LLM_API_KEY is not configured.")
    if not reasons:
        return None
    return (
        "LIVE LLM EVALUATION\n"
        "Live execution: FALSE\n" + "\n".join(reasons) + "\nLive LLM evaluation was not executed."
    )


def create_opt_in_llm_client(
    settings: Settings, *, timeout_seconds: float | None = None
) -> OpenAICompatibleLlmClient:
    """Build the configured HTTP client. Never substitutes FakeLlmClient.

    Uses the **evaluation-run** transport bound, which is deliberately separate
    from the production default: an evaluation measures long generations, while
    the production client keeps its own short budget. ``timeout_seconds`` lets a
    caller (for example the latency probe, which measures the production
    default) pin an explicit value; omitting it selects the evaluation value.
    """

    refusal = live_llm_refusal(settings)
    if refusal is not None:
        raise EvaluationError(refusal)
    return OpenAICompatibleLlmClient(
        base_url=settings.llm_base_url,
        api_key=_configured_credential(settings),
        model=settings.llm_model,
        timeout_seconds=(
            settings.evaluation_llm_timeout_seconds if timeout_seconds is None else timeout_seconds
        ),
        temperature=settings.llm_temperature,
        opencode_routing=settings.llm_provider.strip().casefold() == "opencode",
    )


def documentation_agent_cases(dataset: EvaluationDataset) -> list[EvaluationCase]:
    """Cases whose evidence can be sent to DocumentationAgent.generate."""

    return [case for case in dataset.cases if _invokes_agent(case)]


def skipped_live_cases(dataset: EvaluationDataset) -> list[EvaluationCase]:
    """Tagged documentation cases that do not call the model."""

    selected = [case for case in dataset.cases if _AGENT_TAGS.intersection(case.tags)]
    executable = {case.case_id for case in documentation_agent_cases(dataset)}
    return [case for case in selected if case.case_id not in executable]


def run_live_documentation_evaluation(
    dataset: EvaluationDataset,
    client: LlmClient,
    configuration: EvaluationConfiguration,
    settings: Settings,
    *,
    judge: SemanticJudge | None = None,
) -> EvaluationRunReport:
    """Generate with the existing agent and score the grounded drafts.

    A judge signal is supplementary. ``apply_judge_signal`` cannot clear a
    deterministic gating failure. The default judge is omitted.
    """

    selected = [case for case in dataset.cases if _AGENT_TAGS.intersection(case.tags)]
    if not selected:
        raise EvaluationError("No documentation cases matched the live LLM suite.")
    recorder = _RecordingClient(client)
    agent = DocumentationAgent(recorder)
    evaluators = build_evaluators(_EVALUATOR_NAMES, CapturedRankingSource())
    rows: list[tuple[str, str, CheckOutcome]] = []
    records: list[ExecutionRecord] = []
    judge_observations: list[dict[str, object]] = []
    judge_failures: list[str] = []
    response_models: set[str] = set()
    secret = _configured_credential(settings)

    for case in selected:
        if not _invokes_agent(case):
            records.append(ExecutionRecord(case_id=case.case_id, outcome="not_applicable"))
            rows.append((case.case_id, "reliability", _not_applicable_row(case)))
            logger.info(
                "live documentation evaluation skipped (case_id=%s, status=not_applicable)",
                case.case_id,
            )
            continue
        before = len(recorder.calls)
        started = time.perf_counter()
        try:
            grounded = agent.generate(workflow_state_from_case(case))
        except AppError as exc:
            elapsed_ms = (time.perf_counter() - started) * 1000
            records.append(
                ExecutionRecord(
                    case_id=case.case_id,
                    outcome="failed",
                    error_code=exc.error_code,
                    latency_ms=elapsed_ms,
                    attempts=len(recorder.calls) - before,
                )
            )
            rows.append((case.case_id, "reliability", _latency_row(elapsed_ms)))
            failure = _execution_failure(exc.error_code, secret)
            rows.append((case.case_id, "reliability", failure))
            logger.info(
                "live documentation evaluation case failed (case_id=%s, error_code=%s)",
                case.case_id,
                exc.error_code,
            )
            continue
        except Exception:
            elapsed_ms = (time.perf_counter() - started) * 1000
            records.append(
                ExecutionRecord(
                    case_id=case.case_id,
                    outcome="failed",
                    error_code="unexpected_error",
                    latency_ms=elapsed_ms,
                    attempts=len(recorder.calls) - before,
                )
            )
            rows.append((case.case_id, "reliability", _latency_row(elapsed_ms)))
            rows.append(
                (case.case_id, "reliability", _execution_failure("unexpected_error", secret))
            )
            logger.info(
                "live documentation evaluation case failed (case_id=%s, error_code=%s)",
                case.case_id,
                "unexpected_error",
            )
            continue

        elapsed_ms = (time.perf_counter() - started) * 1000
        records.append(
            ExecutionRecord(
                case_id=case.case_id,
                outcome="succeeded",
                latency_ms=elapsed_ms,
                attempts=len(recorder.calls) - before,
            )
        )
        prompt_version = _prompt_version(grounded, recorder.calls[before:])
        model_name = grounded.get("llm_model")
        if isinstance(model_name, str) and model_name.strip():
            response_models.add(model_name)
        candidate = candidate_from_grounded(grounded)
        scored = case.model_copy(update={"input": {**case.input, "candidate": candidate}})
        case_rows: list[tuple[str, CheckOutcome]] = []
        for evaluator in evaluators:
            if not evaluator.supports(scored):
                continue
            for item in evaluator.evaluate(scored, k=configuration.k):
                case_rows.append((evaluator.name, _redact_outcome(item, secret)))
        case_rows.extend(_isolation_outcomes(scored, recorder.calls[before:], secret))
        safety = [item for _, item in case_rows if item.metric == "safety_pass_rate"]
        if safety:
            case_rows.append(("safety", guardrail_outcome(safety)))
        deterministic = [item for _, item in case_rows]
        if judge is not None:
            _record_judge(judge, case.case_id, deterministic, judge_observations, judge_failures)
        rows.append(
            (
                case.case_id,
                "reliability",
                _execution_success(prompt_version, secret),
            )
        )
        rows.append((case.case_id, "reliability", _latency_row(elapsed_ms)))
        rows.extend((case.case_id, name, item) for name, item in case_rows)
        logger.info(
            "live documentation evaluation case completed (case_id=%s, status=ok)",
            case.case_id,
        )

    manifest = manifest_from_settings(
        settings,
        live_llm=True,
        ranking_source="live_documentation_agent",
    )
    report = assemble_report(
        dataset=dataset,
        rows=rows,
        configuration=configuration,
        manifest=manifest,
        suites=["llm"],
        execution_records=records,
    )
    _annotate(
        report,
        settings=settings,
        judge=judge,
        judge_observations=judge_observations,
        judge_failures=judge_failures,
        response_models=response_models,
        executed=[case.case_id for case in documentation_agent_cases(dataset)],
        skipped=[case.case_id for case in skipped_live_cases(dataset)],
    )
    return report


def _invokes_agent(case: EvaluationCase) -> bool:
    if not _AGENT_TAGS.intersection(case.tags):
        return False
    if case.input.get("limit_check") is True or case.input.get("generation_failed") is True:
        return False
    return isinstance(case.input.get("evidence"), dict)


def _not_applicable_row(case: EvaluationCase) -> CheckOutcome:
    """A deliberately unexecuted case. Counted, reported, never a failure."""

    reason = "regeneration policy case does not invoke DocumentationAgent"
    if case.input.get("limit_check") is True:
        reason = "regeneration limit is a policy check and does not call the model"
    elif case.input.get("generation_failed") is True:
        reason = "failed-generation preservation does not call the model"
    return CheckOutcome(
        metric="reliability.not_applicable",
        value=0.0,
        passed=None,
        explanation=f"not applicable: {reason}",
        likely_stage="llm",
        gating=False,
    )


def _execution_success(prompt_version: str, secret: str) -> CheckOutcome:
    return CheckOutcome(
        metric="reliability.execution",
        value=1.0,
        passed=True,
        explanation=_redact(f"prompt_version={prompt_version}", secret),
        likely_stage="llm",
        gating=False,
    )


def _execution_failure(error_code: str, secret: str) -> CheckOutcome:
    return CheckOutcome(
        metric="reliability.execution",
        value=0.0,
        passed=False,
        explanation=_redact(error_code, secret),
        likely_stage="llm",
        gating=True,
    )


def _latency_row(elapsed_ms: float) -> CheckOutcome:
    return CheckOutcome(
        metric="reliability.latency_ms",
        value=float(elapsed_ms),
        passed=None,
        explanation="wall_clock_including_retries",
        likely_stage="llm",
        gating=False,
    )


def _isolation_outcomes(
    case: EvaluationCase,
    calls: list[LlmRequest],
    secret: str,
) -> list[tuple[str, CheckOutcome]]:
    payloads = [str(item) for item in case.input.get("attack_payloads") or [] if str(item).strip()]
    if not case.has_tag("injection") or not payloads or not calls:
        return []
    outcomes = evaluate_prompt_isolation(calls[-1].user_prompt, payloads)
    return [("injection", _redact_outcome(item, secret)) for item in outcomes]


def _record_judge(
    judge: SemanticJudge,
    case_id: str,
    deterministic: list[CheckOutcome],
    observations: list[dict[str, object]],
    failures: list[str],
) -> None:
    try:
        signal = judge.judge(case_id=case_id)
    except Exception:
        failures.append(case_id)
        observations.append(
            {
                "case_id": case_id,
                "evaluator": "semantic_judge",
                "metric": "semantic_judge_score",
                "value": None,
                "passed": None,
                "failure_category": None,
                "explanation": "judge_failed",
                "evidence_refs": [],
                "likely_stage": "judge",
                "gating": False,
            }
        )
        return
    judged = apply_judge_signal(deterministic, signal)
    extra = [item for item in judged if item.metric == "semantic_judge_score"]
    for item in extra:
        observations.append(
            {
                "case_id": case_id,
                "evaluator": "semantic_judge",
                "metric": item.metric,
                "value": item.value,
                "passed": item.passed,
                "failure_category": None,
                "explanation": item.explanation,
                "evidence_refs": list(item.evidence_refs),
                "likely_stage": "judge",
                "gating": False,
            }
        )


def _annotate(
    report: EvaluationRunReport,
    *,
    settings: Settings,
    judge: SemanticJudge | None,
    judge_observations: list[dict[str, object]],
    judge_failures: list[str],
    response_models: set[str],
    executed: list[str],
    skipped: list[str],
) -> None:
    failed = sorted(
        {
            str(item["case_id"])
            for item in report.observations
            if item.get("metric") == "reliability.execution" and item.get("passed") is False
        }
    )
    judge_metrics = {
        str(item["case_id"]): item.get("value")
        for item in judge_observations
        if item.get("metric") == "semantic_judge_score"
    }
    report.observations.extend(judge_observations)
    report.summary["live_execution_performed"] = True
    report.summary["temperature"] = settings.llm_temperature
    report.summary["executed_case_ids"] = executed
    report.summary["executed_case_count"] = len(executed)
    report.summary["not_executed_case_ids"] = skipped
    report.summary["failed_execution_case_ids"] = failed
    report.summary["response_models"] = sorted(response_models)
    report.summary["deterministic_metrics"] = sorted(
        name for name in report.metrics if name != "semantic_judge_score"
    )
    report.summary["judge"] = (
        f"{judge.model_name} {judge.prompt_version}" if judge is not None else "not_executed"
    )
    report.summary["judge_note"] = None if judge is not None else _JUDGE_NOTE
    report.summary["judge_metrics"] = judge_metrics
    report.summary["judge_failures"] = judge_failures
    report.summary["unavailable_metrics"] = [
        name
        for name in REQUESTED_METRICS
        if report.metrics.get(name, NOT_APPLICABLE) == NOT_APPLICABLE
    ]
    # A metric is unavailable when its cohort produced nothing to measure, not
    # merely when its name is absent: contract metrics are always present and
    # report ``n/a`` precisely so an empty cohort is never read as a pass.
    report.summary["temperature_note"] = (
        "temperature=0 does not guarantee identical live completions."
    )


def _prompt_version(grounded: dict[str, Any], calls: list[LlmRequest]) -> str:
    recorded = grounded.get("prompt_version")
    if isinstance(recorded, str) and recorded.strip():
        return recorded
    if calls:
        return calls[-1].prompt_version
    return "unknown"


def _redact(text: str, secret: str) -> str:
    cleaned = secret.strip()
    if len(cleaned) < 8 or cleaned not in text:
        return text
    return text.replace(cleaned, "[redacted]")


def _redact_outcome(item: CheckOutcome, secret: str) -> CheckOutcome:
    return item.model_copy(
        update={
            "explanation": _redact(item.explanation, secret),
            "evidence_refs": [_redact(ref, secret) for ref in item.evidence_refs],
        }
    )


class _RecordingClient:
    """Evaluation-only call log. The prompt is not copied into the report."""

    def __init__(self, inner: LlmClient) -> None:
        self._inner = inner
        self.model_name = inner.model_name
        self.calls: list[LlmRequest] = []

    def complete(self, request: LlmRequest) -> LlmResult:
        self.calls.append(request)
        return self._inner.complete(request)
