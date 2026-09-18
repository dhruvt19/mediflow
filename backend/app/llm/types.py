"""Typed LLM request/response objects. No provider-specific sampling fields."""

from __future__ import annotations

from dataclasses import dataclass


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
