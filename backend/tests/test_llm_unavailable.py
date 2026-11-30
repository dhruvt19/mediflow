"""Provider overload recovery with real quota accounting and fake HTTP."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.core.config import Settings
from app.core.exception_handlers import register_exception_handlers
from app.core.exceptions import LlmUnavailableError
from app.core.traffic import TrafficControls
from app.llm.client import OpenAICompatibleLlmClient, _retry_after_seconds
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


def exercise(
    tmp_path: Path,
    statuses: list[int],
    *,
    retry_after: str | None = None,
    attempts: int = 3,
) -> tuple[Answer | None, LlmUnavailableError | None, TrafficControls, list[str]]:
    settings = Settings(
        _env_file=None,
        app_env="test",
        traffic_controls_enabled=True,
        traffic_store_path=str(tmp_path / "quota.sqlite3"),
        traffic_key_secret="synthetic-only-key-" * 4,
    )
    controls = TrafficControls(settings, initialize=True)
    models: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        models.append(json.loads(request.content)["model"])
        status = statuses[len(models) - 1]
        if status == 503:
            return httpx.Response(
                status,
                headers={"Retry-After": retry_after} if retry_after is not None else {},
                json=[{"error": {"message": "PRIVATE PROVIDER BODY", "code": 503}}],
            )
        return httpx.Response(
            status,
            json={
                "model": "unchanged-model",
                "choices": [{"message": {"content": '{"ok": true}'}}],
            },
        )

    with httpx.Client(transport=httpx.MockTransport(respond)) as http:
        client = OpenAICompatibleLlmClient(
            base_url="https://fake.invalid/v1",
            api_key="synthetic-key",
            model="unchanged-model",
            timeout_seconds=1,
            http_client=http,
            controls=controls,
        )
        try:
            answer, _ = complete_structured(
                client,
                LlmRequest("test", "test-v1", "JSON only", "Return ok"),
                Answer,
                max_attempts=attempts,
            )
            return answer, None, controls, models
        except LlmUnavailableError as error:
            return None, error, controls, models


def assert_accounting(controls: TrafficControls, attempts: int) -> None:
    with controls.transaction() as db:
        assert db.execute("SELECT count(*) FROM leases").fetchone()[0] == 0
        assert db.execute("SELECT sum(used) FROM counters").fetchone()[0] == attempts * 2
    assert controls.readiness()


def test_overload_then_success_waits_and_keeps_each_call_credit(tmp_path, sleeps) -> None:
    answer, error, controls, models = exercise(tmp_path, [503, 503, 200])
    assert answer is not None and answer.ok and error is None
    assert sleeps == [2, 4]
    assert models == ["unchanged-model"] * 3
    assert_accounting(controls, 3)


def test_exhaustion_keeps_three_attempt_limit_and_safe_error(tmp_path, sleeps) -> None:
    answer, error, controls, models = exercise(tmp_path, [503, 503, 503])
    assert answer is None and error is not None
    assert error.error_code == "llm_provider_failed"
    assert error.status_code == 503
    assert "PRIVATE" not in error.message
    assert sleeps == [2, 4]  # No wait after the final failed attempt.
    assert len(models) == 3
    assert_accounting(controls, 3)


def test_single_attempt_does_not_sleep(tmp_path, sleeps) -> None:
    _, error, controls, models = exercise(tmp_path, [503], attempts=1)
    assert error is not None and len(models) == 1 and sleeps == []
    assert_accounting(controls, 1)


def test_provider_cooldown_is_respected(tmp_path, sleeps) -> None:
    answer, error, controls, models = exercise(tmp_path, [503, 200], retry_after="8")
    assert answer is not None and error is None
    assert sleeps == [8] and len(models) == 2
    assert_accounting(controls, 2)


def test_long_cooldown_is_returned_without_early_retry(tmp_path, sleeps) -> None:
    _, error, controls, models = exercise(tmp_path, [503], retry_after="45")
    assert error is not None and error.retry_after == 45
    assert len(models) == 1 and sleeps == []
    assert_accounting(controls, 1)


@pytest.mark.parametrize("value", [None, "invalid", "-2", "nan", "1.5", "9" * 129])
def test_invalid_cooldown_cannot_create_an_unbounded_sleep(value) -> None:
    assert _retry_after_seconds(value) is None


def test_cooldown_http_dates_and_delta_seconds() -> None:
    assert _retry_after_seconds(" 8 ") == 8
    assert _retry_after_seconds("0") == 0
    future = format_datetime(datetime.now(UTC) + timedelta(seconds=60), usegmt=True)
    assert 59 <= _retry_after_seconds(future) <= 60
    past = format_datetime(datetime.now(UTC) - timedelta(seconds=60), usegmt=True)
    assert _retry_after_seconds(past) == 0


def test_safe_api_error_exposes_cooldown_without_provider_body() -> None:
    app = FastAPI()
    register_exception_handlers(app)

    @app.get("/probe")
    def probe() -> None:
        raise LlmUnavailableError(retry_after=45)

    with TestClient(app) as client:
        response = client.get("/probe")
    assert response.status_code == 503
    assert response.headers["Retry-After"] == "45"
    assert response.headers["Cache-Control"] == "no-store"
    assert response.json()["error_code"] == "llm_provider_failed"
    assert response.json()["message"] == (
        "The AI provider is temporarily busy. Please try again shortly."
    )
