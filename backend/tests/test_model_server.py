"""AUD-027: the model-serving tier's HTTP contract, auth, bounds, overload and logging."""

from __future__ import annotations

import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.model_server import __main__ as entrypoint
from app.model_server.app import create_app
from app.model_server.host import ModelState
from app.model_server.log_format import ModelServerLogFormatter
from app.model_server.settings import ModelServerSettings
from tests.model_server_fakes import (
    EMBEDDING_MODEL,
    RERANKER_MODEL,
    TOKEN,
    FakeEncoder,
    fake_host,
    settings,
)

AUTH = {"Authorization": f"Bearer {TOKEN}"}
SECRET_TEXT = "patient Aarav reports chest pain"  # must never reach a log line


def _client(config: ModelServerSettings | None = None, *, load: bool = True) -> TestClient:
    config = config or settings()
    host, _, _ = fake_host(config)
    if load:
        host.load()
    return TestClient(create_app(config, host=host, load_on_startup=False))


# --- contract ---------------------------------------------------------------------------


def test_query_embeddings_get_the_bge_instruction_documents_do_not() -> None:
    config = settings()
    host, encoder, _ = fake_host(config)
    host.load()
    client = TestClient(create_app(config, host=host, load_on_startup=False))

    query = client.post(
        "/v1/embed", json={"texts": ["sepsis bundle"], "kind": "query"}, headers=AUTH
    )
    document = client.post(
        "/v1/embed",
        json={"texts": ["Give fluids.", "Take cultures."], "kind": "document"},
        headers=AUTH,
    )

    assert query.status_code == document.status_code == 200
    body = query.json()
    assert body["model"] == EMBEDDING_MODEL and body["dimension"] == 384
    assert len(body["vectors"]) == 1 and len(body["vectors"][0]) == 384
    assert len(document.json()["vectors"]) == 2
    assert encoder.calls[-2][0].startswith("Represent this sentence for searching")
    assert encoder.calls[-1] == ["Give fluids.", "Take cultures."]


def test_rerank_returns_scores_in_passage_order() -> None:
    client = _client()

    response = client.post(
        "/v1/rerank",
        json={
            "query": "contact isolation gloves",
            "passages": ["soup", "gloves and gown", "isolation gloves"],
        },
        headers=AUTH,
    )

    assert response.status_code == 200
    assert response.json() == {"model": RERANKER_MODEL, "scores": [0.0, 1.0, 2.0]}


# --- authentication -------------------------------------------------------------------


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer wrong"},
        {"Authorization": f"Basic {TOKEN}"},
        {"Authorization": TOKEN},
    ],
)
def test_inference_needs_the_bearer_token(headers: dict[str, str]) -> None:
    client = _client()

    response = client.post("/v1/embed", json={"texts": ["x"], "kind": "query"}, headers=headers)

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.json()["error_code"] == "unauthorized"


def test_an_unauthenticated_body_is_never_parsed() -> None:
    client = _client()

    response = client.post(
        "/v1/embed", content=b"{not json", headers={"Content-Type": "application/json"}
    )

    assert response.status_code == 401  # not 422: authentication runs first


def test_probes_need_no_token() -> None:
    client = _client()

    assert client.get("/healthz").json() == {"status": "ok"}
    assert client.get("/readyz").json() == {"status": "ready"}


# --- readiness --------------------------------------------------------------------------


def test_readiness_follows_model_loading() -> None:
    config = settings()
    host, _, _ = fake_host(config)
    client = TestClient(create_app(config, host=host, load_on_startup=False))

    loading = client.get("/readyz")
    refused = client.post("/v1/embed", json={"texts": ["x"], "kind": "query"}, headers=AUTH)
    assert loading.status_code == refused.status_code == 503
    assert loading.headers["Retry-After"] == "2"
    assert refused.json()["error_code"] == "models_loading"
    assert client.get("/healthz").status_code == 200  # alive while loading

    assert host.load() is ModelState.READY
    assert client.get("/readyz").status_code == 200


def test_a_failed_load_fails_liveness_and_readiness() -> None:
    config = settings()
    host, encoder, _ = fake_host(config)
    encoder.encode = lambda texts, **_: (_ for _ in ()).throw(OSError("missing files"))  # type: ignore[method-assign]

    assert host.load() is ModelState.FAILED
    client = TestClient(create_app(config, host=host, load_on_startup=False))
    assert client.get("/healthz").status_code == 503
    assert client.get("/readyz").json() == {"status": "failed"}
    refused = client.post("/v1/embed", json={"texts": ["x"], "kind": "query"}, headers=AUTH)
    assert refused.json()["error_code"] == "models_unavailable"


def test_startup_loads_the_models_in_the_background() -> None:
    config = settings()
    host, _, _ = fake_host(config)

    with TestClient(create_app(config, host=host)) as client:
        deadline = time.monotonic() + 5
        while host.state is ModelState.LOADING and time.monotonic() < deadline:
            time.sleep(0.01)
        assert client.get("/readyz").status_code == 200


# --- request bounds ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ({"texts": ["a"] * 5, "kind": "document"}, "texts"),
        ({"texts": ["a" * 101], "kind": "document"}, "characters"),
        ({"texts": ["a" * 100, "b" * 100, "c" * 100], "kind": "document"}, "characters"),
    ],
)
def test_requests_beyond_the_bounds_are_413(payload: dict[str, object], message: str) -> None:
    client = _client(
        settings(
            model_server_max_texts=4,
            model_server_max_text_chars=100,
            model_server_max_request_chars=250,
        )
    )

    response = client.post("/v1/embed", json=payload, headers=AUTH)

    assert response.status_code == 413
    assert response.json()["error_code"] == "request_too_large"
    assert message in response.json()["message"]


def test_the_rerank_query_counts_against_the_bounds() -> None:
    client = _client(settings(model_server_max_text_chars=100, model_server_max_request_chars=250))

    response = client.post("/v1/rerank", json={"query": "q" * 101, "passages": ["p"]}, headers=AUTH)

    assert response.status_code == 413


def test_an_oversized_body_is_refused_before_parsing() -> None:
    config = settings(model_server_max_text_chars=500, model_server_max_request_chars=1000)
    client = _client(config)
    body = json.dumps({"texts": ["a" * (config.max_body_bytes + 10)], "kind": "query"})

    response = client.post(
        "/v1/embed", content=body, headers={**AUTH, "Content-Type": "application/json"}
    )

    assert response.status_code == 413


@pytest.mark.parametrize(
    "payload",
    [
        {"texts": [], "kind": "query"},
        {"texts": [SECRET_TEXT], "kind": "passage"},
        {"texts": [SECRET_TEXT], "kind": "query", "extra": 1},
        {"texts": SECRET_TEXT, "kind": "query"},
    ],
)
def test_invalid_requests_are_422_without_echoing_input(payload: dict[str, object]) -> None:
    client = _client()

    response = client.post("/v1/embed", json=payload, headers=AUTH)

    assert response.status_code == 422
    assert SECRET_TEXT not in response.text
    assert response.json()["error_code"] == "validation_error"


# --- overload ---------------------------------------------------------------------------


def test_overload_is_503_with_retry_after() -> None:
    release = threading.Event()
    config = settings(rag_max_concurrent_inferences=1, rag_request_timeout_seconds=0.05)
    host, _, _ = fake_host(config, encoder=FakeEncoder(release=release))
    release.set()
    host.load()
    release.clear()
    client = TestClient(create_app(config, host=host, load_on_startup=False))

    def call(text: str) -> int:
        payload = {"texts": [text], "kind": "document"}
        return client.post("/v1/embed", json=payload, headers=AUTH).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        holder = pool.submit(call, "first")
        time.sleep(0.05)  # the only slot is held
        refused = client.post(
            "/v1/embed", json={"texts": ["second"], "kind": "document"}, headers=AUTH
        )
        release.set()
        assert holder.result(timeout=5) == 200

    assert refused.status_code == 503
    assert refused.headers["Retry-After"] == "2"
    assert refused.json()["error_code"] == "models_busy"


# --- logging ------------------------------------------------------------------------------


def test_request_logs_carry_counts_and_latency_never_text(caplog: pytest.LogCaptureFixture) -> None:
    client = _client()
    formatter = ModelServerLogFormatter()

    with caplog.at_level(logging.INFO):
        client.post("/v1/embed", json={"texts": [SECRET_TEXT], "kind": "query"}, headers=AUTH)
        client.post(
            "/v1/rerank", json={"query": SECRET_TEXT, "passages": [SECRET_TEXT, "x"]}, headers=AUTH
        )
        client.post("/v1/embed", json={"texts": [SECRET_TEXT], "kind": "bad"}, headers=AUTH)

    lines = [formatter.format(record) for record in caplog.records]
    assert lines and all(SECRET_TEXT not in line for line in lines)
    requests = [json.loads(line) for line in lines if '"model_server.request"' in line]
    assert [(r["operation"], r["text_count"], r["outcome"]) for r in requests] == [
        ("embed.query", 1, "ok"),
        ("rerank", 2, "ok"),
    ]
    assert requests[1]["character_count"] == 2 * len(SECRET_TEXT) + 1
    assert all(isinstance(r["duration_ms"], float) for r in requests)


# --- configuration ------------------------------------------------------------------------


@pytest.mark.parametrize("env", ["production", "staging", None])
@pytest.mark.parametrize("token", ["", "short-token", " " + TOKEN])
def test_outside_development_a_strong_token_is_required(env: str | None, token: str) -> None:
    with pytest.raises(ValidationError) as refused:
        ModelServerSettings(_env_file=None, app_env=env, model_server_token=token)
    assert token.strip() == "" or token.strip() not in str(refused.value)


def test_production_accepts_a_32_character_token() -> None:
    config = ModelServerSettings(_env_file=None, app_env="production", model_server_token=TOKEN)

    assert config.authentication_required
    assert TOKEN not in repr(config)


@pytest.mark.parametrize("env", ["development", "test"])
def test_development_may_run_without_a_token(env: str) -> None:
    config = ModelServerSettings(_env_file=None, app_env=env, model_server_token="")

    assert not config.authentication_required


def test_the_entrypoint_refuses_invalid_settings(capsys: pytest.CaptureFixture[str]) -> None:
    def refused() -> ModelServerSettings:
        return ModelServerSettings(_env_file=None, app_env="production", model_server_token="")

    assert entrypoint.main([], settings_factory=refused) == entrypoint.EXIT_CONFIGURATION
    assert "MODEL_SERVER_TOKEN" in capsys.readouterr().err


def test_without_a_token_the_entrypoint_binds_loopback_only(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    def open_dev() -> ModelServerSettings:
        return ModelServerSettings(_env_file=None, app_env="development", model_server_token="")

    assert (
        entrypoint.main(["--host", "0.0.0.0"], settings_factory=open_dev)
        == entrypoint.EXIT_CONFIGURATION
    )


def test_the_entrypoint_runs_uvicorn_with_args_over_env(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import uvicorn

    runs: list[dict[str, object]] = []
    monkeypatch.setattr(uvicorn, "run", lambda app, **kwargs: runs.append(kwargs))
    monkeypatch.setattr(
        "app.model_server.log_format.configure_model_server_logging", lambda level: None
    )

    def configured() -> ModelServerSettings:
        return settings(model_server_host="127.0.0.1", model_server_port=8090)

    assert (
        entrypoint.main(["--host", "0.0.0.0", "--port", "9100"], settings_factory=configured) == 0
    )
    assert runs[0]["host"] == "0.0.0.0" and runs[0]["port"] == 9100
    assert runs[0]["access_log"] is False and runs[0]["log_config"] is None
