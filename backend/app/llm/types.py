"""Typed LLM request/response objects. No provider-specific sampling fields."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class LlmUsage:
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None


@dataclass(frozen=True, slots=True)
class LlmRequest:
    agent_name: str
    prompt_version: str
    system_prompt: str
    user_prompt: str
    workflow_id: str | None = None
    #: Observational only. Carried into logs so an evaluation failure can be
    #: attributed to a dataset case. Never sent to the provider.
    case_id: str | None = None
    #: Optional output contract. Provider capability decisions belong to the adapter.
    output_schema: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class LlmResult:
    content: str
    model: str
    prompt_version: str
    agent_name: str
    latency_ms: float
    retry_count: int
    usage: LlmUsage
    workflow_id: str | None = None
    #: Observational only. Mirrors :attr:`LlmRequest.case_id`.
    case_id: str | None = None
    #: AUD-051: the provider that answered and the SHA-256 of the prompt
    #: template (system text + output schema, never the request's data).
    provider: str | None = None
    prompt_sha256: str | None = None

    @property
    def provenance(self) -> GenerationProvenance:
        return GenerationProvenance(
            provider=self.provider,
            model=self.model,
            prompt_version=self.prompt_version,
            prompt_sha256=self.prompt_sha256,
        )


@dataclass(frozen=True, slots=True)
class GenerationProvenance:
    """Which model, provider and exact prompt template produced an AI artefact."""

    provider: str | None
    model: str | None
    prompt_version: str | None
    prompt_sha256: str | None
