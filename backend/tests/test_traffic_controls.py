"""MF-05 deterministic clocks, actual SQLite workers, fake HTTP providers."""

from __future__ import annotations

import multiprocessing
import sqlite3
import subprocess
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.core.config import Settings
from app.core.exception_handlers import register_exception_handlers
from app.core.exceptions import (
    LlmProviderError,
    LlmRateLimitError,
    LlmTimeoutError,
)
from app.core.traffic import (
    ProviderInputTooLarge,
    TerminalEvidence,
    TrafficControls,
    TrafficRejected,
    TrafficUnavailable,
    enabled,
    provider_actor,
)
from app.core.traffic_middleware import TrafficLimitMiddleware, client_address
from app.llm.client import OpenAICompatibleLlmClient
from app.llm.structured import complete_structured
from app.llm.types import LlmRequest
from app.models.enums import UserRole
from app.security.jwt import create_access_token


def settings(path: Path, **changes: object) -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        traffic_controls_enabled=True,
        traffic_store_path=str(path),
        traffic_key_secret="test-key-" * 8,
        jwt_secret_key="test-jwt-" * 8,
        **changes,
    )


def fresh_controls(*args, **kwargs) -> TrafficControls:
    kwargs.setdefault("clock", lambda: 100)
    return TrafficControls(*args, initialize=True, **kwargs)


@pytest.fixture
def controls(tmp_path: Path) -> TrafficControls:
    return fresh_controls(settings(tmp_path / "quota.sqlite"), clock=lambda: 100)


def counts(control: TrafficControls) -> tuple[int, int]:
    with sqlite3.connect(control.path) as db:
        return (
            db.execute("SELECT coalesce(sum(used),0) FROM counters").fetchone()[0],
            db.execute("SELECT count(*) FROM leases").fetchone()[0],
        )


def request(text: str = "user") -> LlmRequest:
    return LlmRequest(
        agent_name="test", prompt_version="test", system_prompt="sys", user_prompt=text
    )


def client(control: TrafficControls, handler) -> OpenAICompatibleLlmClient:
    return OpenAICompatibleLlmClient(
        base_url="https://fake.invalid",
        api_key="fake",
        model="fake",
        timeout_seconds=1,
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        controls=control,
    )


def test_inbound_boundary_and_window_rollover(tmp_path: Path) -> None:
    now = [119.2]
    c = fresh_controls(settings(tmp_path / "q", traffic_login_per_minute=2), clock=lambda: now[0])
    for _ in range(2):
        c.inbound("ip:one", login=True, ai=False)
    with pytest.raises(TrafficRejected) as exc:
        c.inbound("ip:one", login=True, ai=False)
    assert exc.value.retry_after == 1
    c.inbound("ip:two", login=True, ai=False)
    now[0] = 120
    c.inbound("ip:one", login=True, ai=False)


def test_ai_quota_rejection_rolls_back_general_charge(tmp_path: Path) -> None:
    c = fresh_controls(settings(tmp_path / "q", traffic_ai_per_minute=1), clock=lambda: 100)
    c.inbound("user:a", login=False, ai=True)
    before = counts(c)
    with pytest.raises(TrafficRejected):
        c.inbound("user:a", login=False, ai=True)
    assert counts(c) == before


def test_global_user_budgets_atomic_and_utc_rollover(tmp_path: Path) -> None:
    now = [86399]
    c = fresh_controls(
        settings(tmp_path / "q", provider_user_calls_per_day=1, provider_global_calls_per_day=2),
        clock=lambda: now[0],
    )
    first = c.reserve_provider("a")
    c.finish_provider(first, terminal=True)
    before = counts(c)
    with pytest.raises(TrafficRejected):
        c.reserve_provider("a")
    assert counts(c) == before
    c.finish_provider(c.reserve_provider("b"), terminal=True)
    with pytest.raises(TrafficRejected) as exc:
        c.reserve_provider("c")
    assert exc.value.retry_after == 1
    now[0] = 86400
    c.reserve_provider("a")


def test_user_global_concurrency_and_uncertain_leases(controls: TrafficControls) -> None:
    a = controls.reserve_provider("a")
    b = controls.reserve_provider("a")
    with pytest.raises(TrafficRejected):
        controls.reserve_provider("a")
    controls.reserve_provider("b")
    controls.reserve_provider("c")
    with pytest.raises(TrafficRejected):
        controls.reserve_provider("d")
    controls.finish_provider(a, terminal=False)
    # Inside the lease window the uncertain call may still run at the provider.
    assert controls.readiness() is False
    with pytest.raises(TrafficRejected):
        controls.reserve_provider("d")
    with pytest.raises(ValueError):
        controls.reconcile(a, provider_confirmed_terminal=False)
    controls.reconcile(
        a,
        provider_confirmed_terminal=True,
        evidence=TerminalEvidence(
            reference_sha256="a" * 64,
            provider_request_reference="synthetic-confirmed-request",
            outcome="completed",
            operator="synthetic-test-operator",
        ),
    )
    controls.finish_provider(b, terminal=True)
    assert controls.reserve_provider("d")


def test_expired_uncertain_lease_frees_its_slot_but_stays_recorded(tmp_path: Path) -> None:
    # AUD-004: one timeout used to disable AI (and /ready) until manual reconciliation.
    c = fresh_controls(settings(tmp_path / "q", provider_concurrency=1), clock=lambda: 100)
    lease = c.reserve_provider("a")
    c.finish_provider(lease, terminal=False)
    with pytest.raises(TrafficRejected):
        c.reserve_provider("b")
    assert not c.readiness()
    spent = counts(c)
    c.clock = lambda: 100 + c.settings.provider_lease_seconds + 1
    assert c.readiness()
    assert [(item["lease_id"], item["uncertain"], item["expired"]) for item in c.status()] == [
        (lease, True, True)
    ]
    assert counts(c) == spent  # Nothing refunded, nothing deleted.
    assert c.reserve_provider("b")
    assert c.reconcile(
        lease,
        provider_confirmed_terminal=True,
        evidence=TerminalEvidence(
            reference_sha256="b" * 64,
            provider_request_reference="synthetic-confirmed-request",
            outcome="failed",
            operator="synthetic-test-operator",
        ),
    )


def test_restart_keeps_budgets_and_crash_slots(tmp_path: Path) -> None:
    s = settings(tmp_path / "q", provider_concurrency=1)
    c = fresh_controls(s)
    c.reserve_provider("a")  # Simulate crash before HTTP outcome reconciliation.
    restarted = TrafficControls(s, clock=lambda: 100)
    with pytest.raises(TrafficRejected):
        restarted.reserve_provider("b")
    assert counts(restarted) == (2, 1)


def _worker(path: str) -> bool:
    c = TrafficControls(
        settings(
            Path(path),
            provider_global_calls_per_day=3,
            provider_concurrency=100,
            provider_user_concurrency=100,
        ),
        clock=lambda: 100,
    )
    try:
        c.reserve_provider("worker")
        return True
    except TrafficRejected:
        return False


def test_independent_processes_share_atomic_quota(tmp_path: Path) -> None:
    path = tmp_path / "shared.sqlite"
    fresh_controls(settings(path))
    with multiprocessing.get_context("spawn").Pool(4) as pool:
        results = pool.map(_worker, [str(path)] * 12)
    assert sum(results) == 3


def test_abrupt_worker_exit_retains_committed_credit_and_slot(tmp_path: Path) -> None:
    s = settings(tmp_path / "crash.sqlite", provider_concurrency=1)
    fresh_controls(s)
    # A minimal child avoids importing this entire API/LLM test module on Windows.
    script = """
import os, sys
from app.core.config import Settings
from app.core.traffic import TrafficControls
s = Settings(_env_file=None, app_env='test', traffic_store_path=sys.argv[1],
             traffic_key_secret='test-key-' * 8, provider_concurrency=1)
control = TrafficControls(s, clock=lambda: 100)
control.reserve_provider('worker')
os._exit(0)
"""
    process = subprocess.run(
        [sys.executable, "-c", script, s.traffic_store_path],
        timeout=30,
        check=False,
        capture_output=True,
    )
    assert process.returncode == 0
    reopened = TrafficControls(s, clock=lambda: 100)
    assert counts(reopened) == (2, 1)
    with pytest.raises(TrafficRejected):
        reopened.reserve_provider("next-worker")


def test_thread_concurrency_admission_is_atomic(tmp_path: Path) -> None:
    c = fresh_controls(
        settings(tmp_path / "q", provider_concurrency=2, provider_user_concurrency=2)
    )

    def attempt(_: int) -> bool:
        try:
            c.reserve_provider("a")
            return True
        except TrafficRejected:
            return False

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(attempt, range(16))) == 2


@pytest.mark.parametrize(
    "peer,forwarded,trusted,expected",
    [
        ("192.0.2.2", "198.51.100.5", [], "192.0.2.2"),
        ("127.0.0.1", "198.51.100.9, 10.0.0.1", ["127.0.0.1/32", "10.0.0.0/8"], "198.51.100.9"),
        ("127.0.0.1", "192.0.2.99, 198.51.100.9", ["127.0.0.1/32"], "198.51.100.9"),
        ("127.0.0.1", "garbage", ["127.0.0.1/32"], "127.0.0.1"),
        ("::1", "2001:db8::1", ["::1/128"], "2001:db8::1"),
    ],
)
def test_proxy_identity(peer, forwarded, trusted, expected) -> None:
    assert client_address(peer, forwarded, trusted) == expected


def app_for(control: TrafficControls) -> tuple[FastAPI, list[str]]:
    app = FastAPI()
    app.add_middleware(TrafficLimitMiddleware, controls=control)
    register_exception_handlers(app)
    calls = []

    @app.post("/api/v1/auth/login")
    @app.post("/api/v1/workflows")
    def endpoint():
        calls.append(provider_actor.get())
        return {"ok": True}

    return app, calls


def test_login_counts_all_names_ignores_spoofed_headers(tmp_path: Path) -> None:
    c = fresh_controls(settings(tmp_path / "q", traffic_login_per_minute=2))
    app, calls = app_for(c)
    with TestClient(app) as http:
        for name in ("existing", "absent"):
            assert http.post("/api/v1/auth/login", data={"username": name}).status_code == 200
        response = http.post("/api/v1/auth/login", headers={"X-Forwarded-For": "1.2.3.4"})
        assert response.status_code == 429
        assert int(response.headers["Retry-After"]) > 0
        assert response.json()["error_code"] == "usage_limit_exceeded"
        assert set(response.json()) == {"error_code", "message", "correlation_id", "details"}
        assert response.json()["details"] is None
    assert len(calls) == 2


def test_valid_jwt_users_have_separate_quotas_and_thread_context(tmp_path: Path) -> None:
    c = fresh_controls(settings(tmp_path / "q", traffic_api_per_minute=1))
    app, calls = app_for(c)
    with TestClient(app) as http:
        for _ in range(2):
            uid = uuid.uuid4()
            jwt = create_access_token(user_id=uid, role=UserRole.ADMIN, settings=c.settings)
            headers = {"Authorization": f"Bearer {jwt}"}
            assert http.post("/api/v1/workflows", headers=headers).status_code == 200
            assert calls[-1] == "user:" + str(uid)
            assert http.post("/api/v1/workflows", headers=headers).status_code == 429
    assert provider_actor.get() == "operator"


@pytest.mark.parametrize("status", [200, 429, 500])
def test_complete_responses_release_slot_but_keep_call_credit(controls, status) -> None:
    def handler(http_request):
        assert http_request.read()
        import json

        assert json.loads(http_request.content)["max_tokens"] == 4096
        assert http_request.extensions["timeout"]["read"] == 1
        return httpx.Response(status, json={"choices": [{"message": {"content": "{}"}}]})

    provider = client(controls, handler)
    if status == 200:
        assert provider.complete(request()).usage.total_tokens is None
    else:
        with pytest.raises((LlmProviderError, LlmRateLimitError)):
            provider.complete(request())
    assert counts(controls) == (2, 0)


def test_timeout_keeps_credit_and_uncertain_slot(controls) -> None:
    def handler(_):
        raise httpx.ReadTimeout("sensitive prompt must not escape")

    with pytest.raises(LlmTimeoutError):
        client(controls, handler).complete(request())
    assert counts(controls) == (2, 1)
    assert not controls.readiness()


def test_input_rejection_before_reservation_and_dispatch(tmp_path: Path) -> None:
    c = fresh_controls(settings(tmp_path / "q", provider_max_input_bytes=6))
    calls = []
    provider = client(c, lambda r: calls.append(r))
    with pytest.raises(ProviderInputTooLarge):
        provider.complete(request("€€"))  # 3 system bytes + 6 UTF-8 bytes.
    assert counts(c) == (0, 0)
    assert calls == []

    def accepted(r):
        calls.append(r)
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    client(c, accepted).complete(request("€"))  # Exactly six UTF-8 input bytes.
    assert len(calls) == 1
    assert counts(c) == (2, 0)


def test_provider_budget_denial_sends_nothing(tmp_path: Path) -> None:
    c = fresh_controls(settings(tmp_path / "q", provider_global_calls_per_day=1))
    c.finish_provider(c.reserve_provider("previous"), terminal=True)
    before = counts(c)
    calls = []
    with pytest.raises(TrafficRejected):
        client(c, lambda r: calls.append(r)).complete(request())
    assert calls == []
    assert counts(c) == before


def test_retry_attempts_each_consume_a_credit(controls) -> None:
    class Tiny(BaseModel):
        value: str

    calls = []

    def handler(r):
        calls.append(r)
        return httpx.Response(500)

    with pytest.raises(LlmProviderError):
        complete_structured(client(controls, handler), request(), Tiny, max_attempts=3)
    assert len(calls) == 3
    assert counts(controls) == (6, 0)


def test_store_disappearance_fails_closed_liveness_bypasses(controls, monkeypatch) -> None:
    import app.core.traffic as traffic

    missing = controls.path.parent / "missing.sqlite"
    controls.path = missing  # No deletion of any existing file.
    monkeypatch.setattr(traffic, "get_settings", lambda: controls.settings)
    app, calls = app_for(controls)

    @app.get("/api/v1/health")
    def health():
        return {"status": "ok"}

    with TestClient(app) as http:
        assert http.post("/api/v1/workflows").status_code == 503
        assert http.get("/api/v1/health").status_code == 200
    assert calls == []
    assert not missing.exists()


def test_bounded_counter_state_rejects_new_subjects(tmp_path: Path) -> None:
    c = fresh_controls(settings(tmp_path / "q", traffic_max_rows=10), clock=lambda: 100)
    for i in range(10):
        c.inbound(str(i), login=False, ai=False)
    with pytest.raises(TrafficUnavailable):
        c.inbound("new", login=False, ai=False)
    c.inbound("0", login=False, ai=False)
    assert counts(c) == (11, 0)
    c.clock = lambda: c.settings.provider_lease_seconds + 120
    c.inbound("new", login=False, ai=False)
    assert counts(c) == (1, 0)


def test_missing_store_on_restart_never_resets_budgets(tmp_path: Path) -> None:
    s = settings(tmp_path / "never-initialized")
    with pytest.raises(TrafficUnavailable):
        TrafficControls(s)
    assert not Path(s.traffic_store_path).exists()
    fresh_controls(s)
    with pytest.raises(TrafficUnavailable):
        fresh_controls(s)
    wrong_key = s.model_copy(update={"traffic_key_secret": "different-private-key-" * 4})
    with pytest.raises(TrafficUnavailable):
        TrafficControls(wrong_key)


def test_store_outage_and_recovery_preserve_quota(controls: TrafficControls) -> None:
    controls.inbound("a", login=False, ai=False)
    path = controls.path
    controls.path = path.parent / "absent"
    with pytest.raises(TrafficUnavailable):
        controls.inbound("a", login=False, ai=False)
    controls.path = path
    controls.inbound("a", login=False, ai=False)
    assert counts(controls) == (2, 0)


def test_limited_budget_stops_provider_retries(tmp_path: Path) -> None:
    c = fresh_controls(settings(tmp_path / "q", provider_global_calls_per_day=1))
    calls = []

    def handler(r):
        calls.append(r)
        return httpx.Response(500)

    class Tiny(BaseModel):
        value: str

    with pytest.raises(TrafficRejected):
        complete_structured(client(c, handler), request(), Tiny, max_attempts=3)
    assert len(calls) == 1
    assert counts(c) == (2, 0)


def test_langchain_thread_context_preserves_provider_actor() -> None:
    from langchain_core.runnables import RunnableLambda

    token = provider_actor.set("user:synthetic")
    try:
        assert (
            RunnableLambda(lambda _: provider_actor.get()).batch([1, 2]) == ["user:synthetic"] * 2
        )
    finally:
        provider_actor.reset(token)


def test_readiness_flags_uncertain_calls_without_breaking_liveness(controls, monkeypatch) -> None:
    from app.api.v1.endpoints import health

    monkeypatch.setattr(health, "get_traffic_controls", lambda: controls)
    app, _ = app_for(controls)
    app.include_router(health.router, prefix="/api/v1")
    with TestClient(app) as http:
        assert http.get("/api/v1/ready").status_code == 200
        controls.finish_provider(controls.reserve_provider("a"), terminal=False)
        response = http.get("/api/v1/ready")
        assert response.status_code == 503
        assert "path" not in response.text
        assert http.get("/api/v1/health").status_code == 200


def test_invalid_jwt_cannot_supply_a_new_quota_identity(tmp_path: Path) -> None:
    c = fresh_controls(settings(tmp_path / "q", traffic_api_per_minute=1))
    app, calls = app_for(c)
    with TestClient(app) as http:
        assert (
            http.post(
                "/api/v1/workflows", headers={"Authorization": "Bearer forged-one"}
            ).status_code
            == 200
        )
        assert (
            http.post(
                "/api/v1/workflows", headers={"Authorization": "Bearer forged-two"}
            ).status_code
            == 429
        )
    assert calls == ["operator"]


def test_partial_http_failure_retains_slot(controls) -> None:
    def interrupted(_):
        raise httpx.ReadError("synthetic partial response")

    with pytest.raises(LlmProviderError):
        client(controls, interrupted).complete(request())
    assert counts(controls) == (2, 1)


def test_bare_live_adapter_without_controls_cannot_dispatch(monkeypatch) -> None:
    import app.llm.client as adapter

    monkeypatch.setattr(adapter, "get_traffic_controls", lambda: None)
    calls = []
    monkeypatch.setattr(adapter.httpx, "Client", lambda **kwargs: calls.append(kwargs))
    provider = adapter.OpenAICompatibleLlmClient(
        base_url="https://fake.invalid",
        api_key="synthetic",
        model="fake",
        timeout_seconds=1,
    )
    with pytest.raises(TrafficUnavailable):
        provider.complete(request())
    assert calls == []


def test_private_keys_not_raw_identifiers(controls) -> None:
    controls.inbound("PATIENT-secret-ip", login=False, ai=False)
    controls.reserve_provider("USER-secret-id")
    with controls.transaction() as transaction:
        assert transaction.execute("PRAGMA synchronous").fetchone()[0] == 3
    with sqlite3.connect(controls.path) as db:
        assert db.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
        text = str(db.execute("SELECT * FROM counters").fetchall())
        text += str(db.execute("SELECT * FROM leases").fetchall())
    assert "PATIENT" not in text
    assert "USER" not in text


def test_unsupported_journal_mode_is_refused(controls) -> None:
    with sqlite3.connect(controls.path) as db:
        db.execute("PRAGMA journal_mode=WAL")
    with pytest.raises(TrafficUnavailable):
        TrafficControls(controls.settings)
    with pytest.raises(TrafficUnavailable):
        controls.inbound("a", login=False, ai=False)


def test_missing_secret_and_production_disable_fail_closed(tmp_path: Path) -> None:
    with pytest.raises(TrafficUnavailable):
        fresh_controls(Settings(_env_file=None, traffic_store_path=str(tmp_path / "q")))
    s = Settings(
        _env_file=None,
        app_env="production",
        jwt_secret_key="L6h9R2x7V0m4Q8s1P5z3N6c9B2w7Y0k4",
        database_url="postgresql+psycopg://mediflow:synthetic-db-credential@127.0.0.1:9/mediflow",
        traffic_key_secret="synthetic-traffic-key-0123456789abcdef",
        traffic_controls_enabled=False,
    )
    with pytest.raises(TrafficUnavailable):
        enabled(s)
