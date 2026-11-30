"""Rate limits back off before retrying; a connection that never opened frees its slot.

Independent audit AUD-004/AUD-005: live 429s were retried immediately and failed
again, and any network error left a permanently uncertain lease. Fake HTTP and
a real quota store; no provider is called.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest
from pydantic import BaseModel

from app.core.config import Settings
from app.core.exceptions import LlmProviderError, LlmRateLimitError, LlmTimeoutError
from app.core.traffic import TrafficControls
from app.llm.client import OpenAICompatibleLlmClient
from app.llm.structured import complete_structured
from app.llm.types import LlmRequest


class Answer(BaseModel):
    ok: bool


@pytest.fixture
def sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    recorded: list[float] = []
    monkeypatch.setattr("app.llm.structured.time.sleep", recorded.append)
    monkeypatch.setattr("app.llm.structured.uniform", lambda low, high: 0)
    return recorded


def _controls(tmp_path: Path) -> TrafficControls:
    settings = Settings(
        _env_file=None,
        app_env="test",
        traffic_controls_enabled=True,
        traffic_store_path=str(tmp_path / "quota.sqlite3"),
        traffic_key_secret="synthetic-only-key-" * 4,
    )
    return TrafficControls(settings, initialize=True)


def _run(
    controls: TrafficControls,
    respond: Callable[[httpx.Request], httpx.Response],
    attempts: int = 3,
) -> Answer:
    with httpx.Client(transport=httpx.MockTransport(respond)) as http:
        client = OpenAICompatibleLlmClient(
            base_url="https://fake.invalid/v1",
            api_key="synthetic-key",
            model="synthetic-model",
            timeout_seconds=1,
            http_client=http,
            controls=controls,
        )
        answer, _ = complete_structured(
            client,
            LlmRequest("test", "test-v1", "JSON only", "Return ok"),
            Answer,
            max_attempts=attempts,
        )
        return answer


def _scripted(statuses: list[int], retry_after: str | None = None):
    calls: list[int] = []

    def respond(request: httpx.Request) -> httpx.Response:
        json.loads(request.content)
        status = statuses[len(calls)]
        calls.append(status)
        if status == 429:
            headers = {"Retry-After": retry_after} if retry_after is not None else {}
            return httpx.Response(429, headers=headers, json={"error": "PRIVATE BODY"})
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"ok": true}'}}]})

    return respond, calls


def _leases(controls: TrafficControls) -> int:
    with controls.transaction() as db:
        return db.execute("SELECT count(*) FROM leases").fetchone()[0]


def test_rate_limit_waits_for_provider_cooldown_then_succeeds(tmp_path, sleeps) -> None:
    controls = _controls(tmp_path)
    respond, calls = _scripted([429, 200], retry_after="3")
    assert _run(controls, respond).ok
    assert sleeps == [3] and calls == [429, 200]
    assert _leases(controls) == 0 and controls.readiness()


def test_rate_limit_without_cooldown_uses_exponential_backoff(tmp_path, sleeps) -> None:
    controls = _controls(tmp_path)
    respond, calls = _scripted([429, 429, 200])
    assert _run(controls, respond).ok
    assert sleeps == [2, 4] and len(calls) == 3


def test_per_minute_token_window_cooldown_is_honoured(tmp_path, sleeps) -> None:
    # Groq returned "retry-after: 13" for its per-minute token window in the live check.
    controls = _controls(tmp_path)
    respond, calls = _scripted([429, 200], retry_after="13")
    assert _run(controls, respond).ok
    assert sleeps == [13] and calls == [429, 200]


def test_long_rate_limit_cooldown_is_returned_without_retry(tmp_path, sleeps) -> None:
    controls = _controls(tmp_path)
    respond, calls = _scripted([429], retry_after="90")
    with pytest.raises(LlmRateLimitError) as caught:
        _run(controls, respond)
    assert caught.value.retry_after == 90
    assert sleeps == [] and calls == [429]
    assert "PRIVATE" not in caught.value.message


@pytest.mark.parametrize(
    ("failure", "error"),
    [
        (httpx.ConnectError("offline"), LlmProviderError),
        (httpx.ConnectTimeout("no route"), LlmTimeoutError),
    ],
)
def test_connection_never_opened_releases_the_lease(tmp_path, sleeps, failure, error) -> None:
    controls = _controls(tmp_path)

    def respond(request: httpx.Request) -> httpx.Response:
        raise failure

    with pytest.raises(error):
        _run(controls, respond)
    assert _leases(controls) == 0
    assert controls.readiness()


def test_read_timeout_after_sending_still_keeps_an_uncertain_lease(tmp_path, sleeps) -> None:
    controls = _controls(tmp_path)

    def respond(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("sent, no answer")

    with pytest.raises(LlmTimeoutError):
        _run(controls, respond, attempts=1)
    # The provider may have executed this attempt: its outcome is unknown.
    assert _leases(controls) == 1
    assert not controls.readiness()
