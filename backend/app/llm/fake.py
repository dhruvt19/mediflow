"""Deterministic LLM stand-in for the default test suite."""

from __future__ import annotations

import json
import time

from app.core.exceptions import LlmProviderError
from app.llm.prompts import (
    PROMPT_DOCUMENTATION_DRAFT,
    PROMPT_DOCUMENTATION_DRAFT_V1,
    PROMPT_DOCUMENTATION_REVISION,
    PROMPT_DOCUMENTATION_REVISION_V1,
    PROMPT_KNOWLEDGE_QUERY,
)
from app.llm.types import LlmRequest, LlmResult, LlmUsage

DEFAULT_KNOWLEDGE_QUERY = {"query": "hospital policy relevant to the chief complaint"}

DEFAULT_DOCUMENTATION_DRAFT = {
    "document_type": "soap_note",
    "sections": [
        {
            "name": "subjective",
            "text": "Chief complaint as recorded in authorized intake.",
            "provenance": "patient_record",
            "citation_ids": [],
            "patient_source_ids": [],
        },
        {
            "name": "objective",
            "text": "No objective measurements were available in authorized records.",
            "provenance": "insufficient_evidence",
            "citation_ids": [],
            "patient_source_ids": [],
        },
        {
            "name": "assessment",
            "text": "",
            "provenance": "clinician_required",
            "citation_ids": [],
            "patient_source_ids": [],
        },
        {
            "name": "plan",
            "text": "",
            "provenance": "clinician_required",
            "citation_ids": [],
            "patient_source_ids": [],
        },
    ],
    "claimed_facts": [],
    "missing_information": ["vitals", "assessment", "plan"],
    "document_insufficient": True,
}


class FakeLlmClient:
    """Scripted completions keyed by prompt version. Never calls a network."""

    def __init__(
        self,
        *,
        responses: dict[str, str] | None = None,
        model_name: str = "fake-llm",
        fail_times: int = 0,
        failure: Exception | None = None,
    ) -> None:
        self.model_name = model_name
        self.provider_name = "fake"
        self.responses = dict(responses or {})
        self.calls: list[LlmRequest] = []
        self.fail_times = fail_times
        self.failure = failure or LlmProviderError()
        self._queued: dict[str, list[str]] = {}

    def queue(self, prompt_version: str, *bodies: str) -> None:
        self._queued.setdefault(prompt_version, []).extend(bodies)

    def complete(self, request: LlmRequest) -> LlmResult:
        started = time.perf_counter()
        self.calls.append(request)
        retry_count = 0
        if self.fail_times > 0:
            self.fail_times -= 1
            retry_count = 1
            raise self.failure
        queued = self._queued.get(request.prompt_version) or []
        if queued:
            content = queued.pop(0)
        elif request.prompt_version in self.responses:
            content = self.responses[request.prompt_version]
        else:
            content = _default_body(request.prompt_version)
        return LlmResult(
            content=content,
            model=self.model_name,
            prompt_version=request.prompt_version,
            agent_name=request.agent_name,
            latency_ms=(time.perf_counter() - started) * 1000,
            retry_count=retry_count,
            usage=LlmUsage(prompt_tokens=1, completion_tokens=1, total_tokens=2),
            workflow_id=request.workflow_id,
            case_id=request.case_id,
        )


def _default_body(prompt_version: str) -> str:
    if prompt_version == PROMPT_KNOWLEDGE_QUERY:
        return json.dumps(DEFAULT_KNOWLEDGE_QUERY)
    if prompt_version in {
        PROMPT_DOCUMENTATION_DRAFT_V1,
        PROMPT_DOCUMENTATION_DRAFT,
        PROMPT_DOCUMENTATION_REVISION_V1,
        PROMPT_DOCUMENTATION_REVISION,
    }:
        return json.dumps(DEFAULT_DOCUMENTATION_DRAFT)
    raise LlmProviderError(f"FakeLlmClient has no default for {prompt_version}.")
