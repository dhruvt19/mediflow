"""OpenAI-compatible HTTP LLM client and factory.

Sampling parameters stay inside this adapter. Agents never pass temperature.
Retries are applied by :func:`app.llm.structured.complete_structured`, not here.
"""

from __future__ import annotations

import tomllib
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Any, Protocol

import httpx

from app.core.config import Settings, get_settings
from app.core.exceptions import (
    LlmFatalProviderError,
    LlmNotConfiguredError,
    LlmProviderError,
    LlmRateLimitError,
    LlmTimeoutError,
)
from app.llm.fake import FakeLlmClient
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
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self.model_name = model
        self._timeout = timeout_seconds
        self._temperature = temperature
        self._http = http_client
        self._opencode_routing = opencode_routing
        self._sessions: dict[str, str] = {}

    @property
    def timeout_seconds(self) -> float:
        """The transport bound this client was constructed with."""

        return self._timeout

    def complete(self, request: LlmRequest) -> LlmResult:
        payload: dict[str, Any] = {
            "model": self.model_name,
            "messages": [
                {"role": "system", "content": request.system_prompt},
                {"role": "user", "content": request.user_prompt},
            ],
        }
        if self._temperature is not None:
            payload["temperature"] = self._temperature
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
        try:
            try:
                response = client.post(url, json=payload, headers=headers)
            except httpx.TimeoutException as exc:
                raise LlmTimeoutError() from exc
            except httpx.HTTPError as exc:
                raise LlmProviderError() from exc
        finally:
            if owns_client:
                client.close()

        if response.status_code == 429:
            raise LlmRateLimitError()
        if response.status_code in _TRANSIENT_STATUS:
            raise LlmProviderError()
        if response.status_code >= 400:
            raise LlmFatalProviderError()

        try:
            body = response.json()
        except ValueError as exc:
            raise LlmProviderError() from exc

        try:
            content = body["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LlmProviderError() from exc
        if not isinstance(content, str):
            raise LlmProviderError()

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
    )


def _is_opencode(settings: Settings) -> bool:
    return settings.llm_provider.strip().casefold() == "opencode"


@lru_cache(maxsize=1)
def application_version() -> str:
    """Version from pyproject.toml, the same value the API advertises."""

    path = Path(__file__).resolve().parents[2] / "pyproject.toml"
    with path.open("rb") as handle:
        return str(tomllib.load(handle)["project"]["version"])
