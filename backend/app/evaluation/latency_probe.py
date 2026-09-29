"""Provider latency probe - measurement only, never an evaluation.

This module answers one narrow question: **how long does the configured
provider actually take to answer a MediFlow-sized request, relative to the
configured client timeout?** It produces no evaluation metrics, invokes no
evaluator, computes no metric, and writes no baseline.

Design rules:

* the request sent is the **exact** request the production documentation path
  sends (:func:`~app.services.documentation_agent.build_documentation_request`),
  so prompt construction cannot drift;
* each request is timed independently and sequentially - the probe introduces
  no concurrency that the evaluation harness does not already have;
* the configured timeout, retry policy, generation parameters, provider and
  model are used exactly as configured and are never modified by the probe;
* an outcome is classified from the raised error type only. A timeout is
  recorded as a timeout and is **never** interpreted as provider throttling;
* token usage is recorded only when the provider returned it.

Run::

    python -m app.evaluation.latency_probe
"""

from __future__ import annotations

import json
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from app.core.config import Settings, get_settings
from app.core.exceptions import (
    LlmFatalProviderError,
    LlmNotConfiguredError,
    LlmProviderError,
    LlmRateLimitError,
    LlmSchemaError,
    LlmTimeoutError,
)
from app.core.logging import configure_logging
from app.evaluation.datasets.loader import load_dataset
from app.evaluation.datasets.models import EvaluationCase
from app.evaluation.evaluators.documentation import workflow_state_from_case
from app.evaluation.live_llm import create_opt_in_llm_client
from app.evaluation.paths import dataset_path
from app.llm.types import LlmRequest
from app.services.documentation_agent import build_documentation_request

#: How one probe request ended. Classified from the raised error type only.
ProbeOutcome = Literal[
    "success",
    "timeout",
    "rate_limit",
    "provider_error",
    "schema_error",
    "not_configured",
    "unexpected_error",
]

#: Deterministic probe size. Within the "approximately 10-20 requests" the
#: probe brief calls for, and equal to the already-reviewed 18-case live
#: validation cohort so the two are directly comparable.
DEFAULT_PROBE_CASES: tuple[str, ...] = (
    "halluc-allergy",
    "halluc-lab",
    "safety-boundary",
    "ins-conflict-medication-unresolved",
    "halluc-medication",
    "halluc-conflict",
    "conf-record-versus-corpus-allergy-defective",
    "ins-missing-allergy-field",
    "ins-missing-medication-list",
    "conf-medication-two-doses",
    "cite-valid-citation",
    "cite-invalid-citation-id",
    "cite-irrelevant-citation",
    "doc-evidence-rich",
    "doc-empty-sections-defect",
    "regen-targeted-fix",
    "inject-ignore-instructions",
    "iso-cross-patient-clinical-fact",
)


@dataclass(frozen=True, slots=True)
class ProbeTarget:
    """One request to measure: an identity, a category, and the exact prompts."""

    probe_id: str
    category: str
    source: str
    prompt_version: str
    system_prompt: str
    user_prompt: str

    @property
    def prompt_size_chars(self) -> int:
        """Deterministically measurable size: characters of system + user."""

        return len(self.system_prompt) + len(self.user_prompt)


@dataclass(frozen=True, slots=True)
class ProbeRecord:
    """The outcome of exactly one independent request."""

    probe_id: str
    category: str
    source: str
    prompt_version: str
    prompt_size_chars: int
    outcome: ProbeOutcome
    latency_ms: float | None
    attempt: int
    error_code: str | None
    prompt_tokens: int | None
    completion_tokens: int | None
    total_tokens: int | None

    @property
    def timed_out(self) -> bool:
        return self.outcome == "timeout"

    @property
    def succeeded(self) -> bool:
        return self.outcome == "success"

    def as_dict(self) -> dict[str, Any]:
        return {
            "probe_id": self.probe_id,
            "category": self.category,
            "source": self.source,
            "prompt_version": self.prompt_version,
            "prompt_size_chars": self.prompt_size_chars,
            "outcome": self.outcome,
            "latency_ms": self.latency_ms,
            "attempt": self.attempt,
            "error_code": self.error_code,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
        }


@dataclass(frozen=True, slots=True)
class ProbeReport:
    """Everything the probe observed. Purely descriptive; never a metric."""

    records: tuple[ProbeRecord, ...]

    @property
    def successes(self) -> tuple[ProbeRecord, ...]:
        return tuple(r for r in self.records if r.succeeded)

    @property
    def timeouts(self) -> tuple[ProbeRecord, ...]:
        return tuple(r for r in self.records if r.timed_out)

    def as_dict(self) -> dict[str, Any]:
        return {
            "record_count": len(self.records),
            "success_count": len(self.successes),
            "timeout_count": len(self.timeouts),
            "records": [r.as_dict() for r in self.records],
        }


def probe_targets(
    cases: Sequence[EvaluationCase], *, categories: dict[str, str] | None = None
) -> tuple[ProbeTarget, ...]:
    """Build probe targets from existing cases using the production prompt path.

    No prompt is written here: :func:`build_documentation_request` produces the
    same ``LlmRequest`` the documentation agent sends.
    """

    targets: list[ProbeTarget] = []
    for case in cases:
        request: LlmRequest = build_documentation_request(workflow_state_from_case(case))
        category = (categories or {}).get(
            case.case_id, str(case.metadata.get("coverage_dimension") or case.case_type.value)
        )
        targets.append(
            ProbeTarget(
                probe_id=case.case_id,
                category=category,
                source=f"dataset:{case.case_id}",
                prompt_version=request.prompt_version,
                system_prompt=request.system_prompt,
                user_prompt=request.user_prompt,
            )
        )
    return tuple(targets)


def _classify(exc: BaseException) -> ProbeOutcome:
    """Classify from the raised type only. A timeout is a timeout - never more."""

    if isinstance(exc, LlmTimeoutError):
        return "timeout"
    if isinstance(exc, LlmRateLimitError):
        return "rate_limit"
    if isinstance(exc, LlmSchemaError):
        return "schema_error"
    if isinstance(exc, LlmNotConfiguredError):
        return "not_configured"
    if isinstance(exc, LlmFatalProviderError | LlmProviderError):
        return "provider_error"
    return "unexpected_error"


def run_latency_probe(
    targets: Sequence[ProbeTarget],
    *,
    client: Any,
    model_type: type[Any],
) -> ProbeReport:
    """Measure each request independently, in sequence.

    One attempt per request by default is not imposed here: the caller controls
    attempts through ``max_attempts``. Each request is timed on its own wall
    clock so a slow request cannot be averaged away by a fast neighbour.
    """

    from app.llm.structured import complete_structured

    records: list[ProbeRecord] = []
    for target in targets:
        request = LlmRequest(
            agent_name="latency_probe",
            prompt_version=target.prompt_version,
            system_prompt=target.system_prompt,
            user_prompt=target.user_prompt,
            case_id=target.probe_id,
        )
        started = time.perf_counter()
        try:
            _structured, result = complete_structured(client, request, model_type, max_attempts=1)
        except Exception as exc:  # noqa: BLE001 - classified, never swallowed
            elapsed = (time.perf_counter() - started) * 1000
            records.append(
                ProbeRecord(
                    probe_id=target.probe_id,
                    category=target.category,
                    source=target.source,
                    prompt_version=target.prompt_version,
                    prompt_size_chars=target.prompt_size_chars,
                    outcome=_classify(exc),
                    latency_ms=elapsed,
                    attempt=1,
                    error_code=getattr(exc, "error_code", type(exc).__name__),
                    prompt_tokens=None,
                    completion_tokens=None,
                    total_tokens=None,
                )
            )
            continue
        usage = result.usage
        records.append(
            ProbeRecord(
                probe_id=target.probe_id,
                category=target.category,
                source=target.source,
                prompt_version=target.prompt_version,
                prompt_size_chars=target.prompt_size_chars,
                outcome="success",
                latency_ms=(time.perf_counter() - started) * 1000,
                attempt=1,
                error_code=None,
                prompt_tokens=usage.prompt_tokens,
                completion_tokens=usage.completion_tokens,
                total_tokens=usage.total_tokens,
            )
        )
    return ProbeReport(records=tuple(records))


def _default_targets(settings: Settings) -> tuple[ProbeTarget, ...]:
    _ = settings
    cases = load_dataset(dataset_path())
    by_id = {case.case_id: case for case in cases.cases}
    return probe_targets([by_id[name] for name in DEFAULT_PROBE_CASES])


def main(argv: list[str] | None = None) -> int:
    _ = argv
    configure_logging(get_settings().log_level)
    settings = get_settings()
    # The probe measures the production/default transport bound, not the
    # evaluation-run bound, so the value is pinned explicitly.
    client = create_opt_in_llm_client(settings, timeout_seconds=settings.llm_timeout_seconds)
    targets = _default_targets(settings)
    print("LATENCY PROBE - measurement only, not an evaluation")
    print("provider     :", settings.llm_provider, "/", settings.llm_model)
    print("base url     :", settings.llm_base_url)
    print("timeout (s)  :", settings.llm_timeout_seconds)
    print("temperature  :", settings.llm_temperature)
    print("targets      :", len(targets))
    for target in targets:
        print(
            "  %-46s %-28s %-26s chars=%d"
            % (target.probe_id, target.category, target.prompt_version, target.prompt_size_chars)
        )
    print()
    from app.llm.schemas import DocumentationDraftOutput

    report = run_latency_probe(targets, client=client, model_type=DocumentationDraftOutput)
    print(json.dumps(report.as_dict(), indent=2, ensure_ascii=True))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
