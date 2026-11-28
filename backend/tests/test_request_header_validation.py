"""AUD-016: Idempotency-Key and X-Correlation-ID are validated at the edge.

A 400-character Idempotency-Key used to reach a String(255) column and fail as an
HTTP 500, and any caller-supplied X-Correlation-ID - free text included - was echoed
and stored. Database-free.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.core.exception_handlers import register_exception_handlers
from app.core.middleware import correlation_id_middleware, inbound_correlation_id
from app.dependencies.idempotency import get_idempotency_key


def _app() -> FastAPI:
    app = FastAPI()
    app.middleware("http")(correlation_id_middleware)
    register_exception_handlers(app)

    @app.post("/echo")
    def echo(key: str | None = Depends(get_idempotency_key)) -> dict:
        return {"key": key}

    return app


@pytest.fixture
def client() -> TestClient:
    return TestClient(_app())


@pytest.mark.parametrize(
    "key",
    [str(uuid.uuid4()), uuid.uuid4().hex, "task-once", "1764201234567-3", "a" * 128],
)
def test_opaque_idempotency_keys_are_accepted(client: TestClient, key: str) -> None:
    response = client.post("/echo", headers={"Idempotency-Key": key})
    assert response.status_code == 200
    assert response.json() == {"key": key}


def test_a_missing_or_empty_key_means_no_idempotency(client: TestClient) -> None:
    assert client.post("/echo").json() == {"key": None}
    assert client.post("/echo", headers={"Idempotency-Key": ""}).json() == {"key": None}


@pytest.mark.parametrize("key", ["a" * 129, "x" * 400, "has space", "semi;colon", "-leading"])
def test_unsafe_idempotency_keys_are_a_422_not_a_500(client: TestClient, key: str) -> None:
    response = client.post("/echo", headers={"Idempotency-Key": key})
    assert response.status_code == 422
    assert response.json()["error_code"] == "invalid_idempotency_key"


@pytest.mark.parametrize("token", ["phase12-security", str(uuid.uuid4()), "a" * 64])
def test_opaque_correlation_ids_are_kept(client: TestClient, token: str) -> None:
    response = client.post("/echo", headers={"X-Correlation-ID": token})
    assert response.headers["X-Correlation-ID"] == token


@pytest.mark.parametrize("supplied", ["Jane Doe, DOB 1990-01-01", "a" * 65, "<script>", ""])
def test_unsafe_correlation_ids_are_replaced_by_a_server_uuid(
    client: TestClient, supplied: str
) -> None:
    response = client.post("/echo", headers={"X-Correlation-ID": supplied})
    assigned = response.headers["X-Correlation-ID"]
    assert assigned != supplied
    assert str(uuid.UUID(assigned)) == assigned


def test_inbound_correlation_id_without_a_header_is_a_new_uuid() -> None:
    first, second = inbound_correlation_id(None), inbound_correlation_id(None)
    assert first != second
    assert str(uuid.UUID(first)) == first
