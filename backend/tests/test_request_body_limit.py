"""AUD-019: a global request-body limit runs before routing and authentication.

Database-free. The probe route requires an Authorization header that is never
sent, so a 413 proves the body was refused before the dependency could run, and
the route's call counter proves the app never saw an oversized declared body.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.testclient import TestClient

from app.core.payload_limits import RequestBodyLimitMiddleware
from app.schemas.resource_budgets import MAX_CLINICAL_BODY_BYTES

LIMIT = 1_000_000
UPLOAD_LIMIT = 3_000_000
calls: list[str] = []


def _require_auth(authorization: str | None = Header(default=None)) -> None:
    if authorization is None:
        raise HTTPException(status_code=401, detail="unauthenticated")


def _app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(RequestBodyLimitMiddleware, default_limit=LIMIT, upload_limit=UPLOAD_LIMIT)

    @app.post("/api/v1/anything")
    async def anything(request: Request) -> dict:
        calls.append("anything")
        return {"size": len(await request.body())}

    @app.post("/api/v1/protected", dependencies=[Depends(_require_auth)])
    async def protected(request: Request) -> dict:
        calls.append("protected")
        return {"size": len(await request.body())}

    @app.post("/api/v1/patients/{patient_id}/files")
    async def upload(patient_id: str, request: Request) -> dict:
        calls.append("upload")
        return {"size": len(await request.body())}

    return app


@pytest.fixture
def client() -> TestClient:
    calls.clear()
    return TestClient(_app())


def _chunks(total: int, size: int = 64_000) -> Iterator[bytes]:
    sent = 0
    while sent < total:
        part = min(size, total - sent)
        sent += part
        yield b"x" * part


def test_a_normal_body_passes_through_unchanged(client: TestClient) -> None:
    response = client.post("/api/v1/anything", content=b"x" * 10_000)
    assert response.status_code == 200
    assert response.json() == {"size": 10_000}


def test_a_declared_oversized_body_is_refused_before_the_app_runs(client: TestClient) -> None:
    response = client.post("/api/v1/protected", content=b"x" * (LIMIT + 1))
    assert response.status_code == 413
    assert response.json()["error_code"] == "payload_too_large"
    assert calls == []  # neither the route nor its auth dependency ran


def test_an_oversized_chunked_body_is_cut_off_at_the_limit(client: TestClient) -> None:
    response = client.post("/api/v1/anything", content=_chunks(LIMIT * 3))
    assert response.status_code == 413
    assert response.json()["error_code"] == "payload_too_large"


def test_a_chunked_body_under_the_limit_is_read_in_full(client: TestClient) -> None:
    response = client.post("/api/v1/anything", content=_chunks(LIMIT - 10))
    assert response.status_code == 200
    assert response.json() == {"size": LIMIT - 10}


def test_file_uploads_get_their_own_larger_limit(client: TestClient) -> None:
    ok = client.post("/api/v1/patients/p1/files", content=b"x" * (LIMIT * 2))
    assert ok.status_code == 200
    too_big = client.post("/api/v1/patients/p1/files", content=b"x" * (UPLOAD_LIMIT + 1))
    assert too_big.status_code == 413


def test_get_requests_and_unauthenticated_small_bodies_behave_as_before(client: TestClient) -> None:
    assert client.post("/api/v1/protected", content=b"{}").status_code == 401
    assert client.get("/api/v1/anything").status_code == 405


def test_the_global_limit_never_undercuts_the_clinical_limit() -> None:
    middleware = RequestBodyLimitMiddleware(_app(), default_limit=10)
    assert middleware.default_limit == MAX_CLINICAL_BODY_BYTES
    assert middleware.upload_limit >= middleware.default_limit


def test_the_real_app_installs_the_limit_with_the_file_size_ceiling() -> None:
    from app.core.config import get_settings
    from app.main import create_app

    settings = get_settings()
    app = create_app()
    installed = [m for m in app.user_middleware if m.cls is RequestBodyLimitMiddleware]
    assert len(installed) == 1
    assert installed[0].kwargs["default_limit"] == settings.request_body_max_bytes
    assert installed[0].kwargs["upload_limit"] > settings.file_max_size_bytes
