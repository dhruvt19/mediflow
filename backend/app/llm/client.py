"""OpenAI-compatible HTTP LLM client and factory.

Sampling parameters stay inside this adapter. Agents never pass temperature.
Retries are applied by :func:`app.llm.structured.complete_structured`, not here.
"""

from __future__ import annotations

import json
import tomllib
import uuid
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from functools import lru_cache
from math import ceil
from pathlib import Path
from typing import Any, Protocol

import httpx

from app.core.config import Settings, get_settings
from app.core.exceptions import (
    LlmFatalProviderError,
    LlmNotConfiguredError,
    LlmProviderError,
    LlmRateLimitError,
    LlmSchemaError,
    LlmTimeoutError,
    LlmUnavailableError,
)
from app.core.observability import observed
from app.core.traffic import (
    ProviderInputTooLarge,
    TrafficControls,
    TrafficUnavailable,
    enabled,
    get_traffic_controls,
    provider_actor,
)
from app.llm.fake import FakeLlmClient
from app.llm.output_contract import groq_response_format
from app.llm.types import LlmRequest, LlmResult, LlmUsage

_TRANSIENT_STATUS = {408, 409, 425, 429, 500, 502, 503, 504}


class LlmClient(Protocol):
    model_name: str

    def complete(self, request: LlmRequest) -> LlmResult: ...


class UnconfiguredLlmClient:
    """Fails explicitly when no API key is configured (non-test)."""

    def __init__(self, *, model_name: str) -> None:
        self.model_name = model_name

    def complete(self, request: LlmRequest) -> LlmResult:
        raise LlmNotConfiguredError()


class OpenAICompatibleLlmClient:
    """POST /chat/completions against an OpenAI-compatible base URL."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        timeout_seconds: float,
        temperature: float | None = None,
        http_client: httpx.Client | None = None,
        opencode_routing: bool = False,
        controls: TrafficControls | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self.model_name = model
        self._timeout = timeout_seconds
        self._temperature = temperature
        self._http = http_client
        self._opencode_routing = opencode_routing
        self._sessions: dict[str, str] = {}
        self._controls = controls
        self._settings = settings

    @property
    def timeout_seconds(self) -> float:
        """The transport bound this client was constructed with."""

        return self._timeout

    @observed("llm.provider")
    def complete(self, request: LlmRequest) -> LlmResult:
        if self._controls is None and self._settings is not None and enabled(self._settings):
            self._controls = TrafficControls(self._settings)
        controls = self._controls or (get_traffic_controls() if self._settings is None else None)
        if controls is None and self._http is None:
            # Test mode may inject a fake transport; it never enables bare live dispatch.
            raise TrafficUnavailable()
        payload: dict[str, Any] = {
            "model": self.model_name,
            "messages": [
                {"role": "system", "content": request.system_prompt},
                {"role": "user", "content": request.user_prompt},
            ],
        }
        response_format = groq_response_format(
            request.output_schema, base_url=self._base_url, model=self.model_name
        )
        if response_format is not None:
            payload["response_format"] = response_format
        if controls is not None:
            size = len(request.system_prompt.encode("utf-8")) + len(
                request.user_prompt.encode("utf-8")
            )
            if response_format is not None:
                size += len(json.dumps(response_format, ensure_ascii=False).encode("utf-8"))
            if size > controls.settings.provider_max_input_bytes:
                raise ProviderInputTooLarge()
        if self._temperature is not None:
            payload["temperature"] = self._temperature
        if controls is not None:
            payload["max_tokens"] = controls.settings.provider_max_output_tokens
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        if self._opencode_routing:
            headers["x-opencode-session"] = self._session_id(request.workflow_id)
            headers["User-Agent"] = f"MediFlow/{application_version()}"
        url = f"{self._base_url}/chat/completions"
        owns_client = self._http is None
        client = self._http or httpx.Client(timeout=self._timeout)
        lease = None
        terminal = False
        try:
            if controls is not None:
                lease = controls.reserve_provider(provider_actor.get())
            try:
                response = client.post(url, json=payload, headers=headers, timeout=self._timeout)
                terminal = True  # A complete HTTP response ended this attempt.
            except httpx.TimeoutException as exc:
                raise LlmTimeoutError() from exc
            except httpx.HTTPError as exc:
                raise LlmProviderError() from exc
        finally:
            try:
                if controls is not None and lease is not None:
                    controls.finish_provider(lease, terminal=terminal)
            finally:
                if owns_client:
                    client.close()

        if response.status_code == 429:
            raise LlmRateLimitError()
        if response.status_code == 503:
            raise LlmUnavailableError(
                retry_after=_retry_after_seconds(response.headers.get("Retry-After"))
            )
        if response.status_code in _TRANSIENT_STATUS:
            raise LlmProviderError()
        if response.status_code >= 400:
            raise LlmFatalProviderError()

        try:
            body = response.json()
        except (ValueError, RecursionError) as exc:
            raise LlmProviderError() from exc

        try:
            choice = body["choices"][0]
            message = choice["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LlmProviderError() from exc
        if not isinstance(message, dict):
            raise LlmProviderError()
        if message.get("refusal"):
            raise LlmFatalProviderError("The language model declined to generate this draft.")
        content = message.get("content")
        if not isinstance(content, str):
            raise LlmProviderError()
        finish_reason = choice.get("finish_reason")
        if finish_reason is not None and finish_reason != "stop":
            # Parseable JSON can still be a truncated or filtered completion.
            raise LlmSchemaError("The language model did not finish the structured response.")
        if response_format is not None and finish_reason != "stop":
            raise LlmSchemaError("The language model omitted completion status.")

        usage_raw = body.get("usage") if isinstance(body.get("usage"), dict) else {}
        usage = LlmUsage(
            prompt_tokens=_optional_int(usage_raw.get("prompt_tokens")),
            completion_tokens=_optional_int(usage_raw.get("completion_tokens")),
            total_tokens=_optional_int(usage_raw.get("total_tokens")),
        )
        model = body.get("model") if isinstance(body.get("model"), str) else self.model_name
        return LlmResult(
            content=content,
            model=model,
            prompt_version=request.prompt_version,
            agent_name=request.agent_name,
            latency_ms=0.0,
            retry_count=0,
            usage=usage,
            workflow_id=request.workflow_id,
            case_id=request.case_id,
        )

    def _session_id(self, workflow_id: str | None) -> str:
        """One id per workflow. A new client starts a new conversation."""

        key = workflow_id or ""
        session = self._sessions.get(key)
        if session is None:
            session = str(uuid.uuid4())
            self._sessions[key] = session
        return session


def _retry_after_seconds(value: str | None) -> int | None:
    """Parse bounded HTTP delay/date metadata without exposing provider bodies."""
    if value is None or len(value) > 128:
        return None
    value = value.strip()
    if value.isascii() and value.isdigit():
        return int(value)
    try:
        instant = parsedate_to_datetime(value)
        if instant.tzinfo is None:
            return None
        return max(0, ceil((instant - datetime.now(UTC)).total_seconds()))
    except (ValueError, TypeError, OverflowError):
        return None


def _optional_int(value: object) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def create_llm_client(settings: Settings | None = None) -> LlmClient:
    """Test env always gets FakeLlmClient. Live uses OpenAI-compatible HTTP."""

    settings = settings or get_settings()
    if settings.is_test:
        return FakeLlmClient(model_name=settings.llm_model)
    if not (settings.llm_api_key or "").strip():
        return UnconfiguredLlmClient(model_name=settings.llm_model)
    return OpenAICompatibleLlmClient(
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key,
        model=settings.llm_model,
        timeout_seconds=settings.llm_timeout_seconds,
        temperature=settings.llm_temperature,
        opencode_routing=_is_opencode(settings),
        settings=settings,
    )


def _is_opencode(settings: Settings) -> bool:
    return settings.llm_provider.strip().casefold() == "opencode"


@lru_cache(maxsize=1)
def application_version() -> str:
    """Version from pyproject.toml, the same value the API advertises."""

    path = Path(__file__).resolve().parents[2] / "pyproject.toml"
    with path.open("rb") as handle:
        return str(tomllib.load(handle)["project"]["version"])
