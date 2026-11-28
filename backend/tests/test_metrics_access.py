"""AUD-028: operational metrics are readable only by the scraper token or an administrator."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.models.user import User
from tests.conftest import auth_header

SCRAPER_TOKEN = "metrics-scraper-token-" + "x" * 24
ENDPOINTS = ["/api/v1/metrics", "/api/v1/metrics/prometheus"]


@pytest.fixture
def scraper_token():  # type: ignore[no-untyped-def]
    configured = get_settings().model_copy(update={"metrics_token": SCRAPER_TOKEN})
    app.dependency_overrides[get_settings] = lambda: configured
    yield SCRAPER_TOKEN
    app.dependency_overrides.pop(get_settings, None)


@pytest.mark.parametrize("path", ENDPOINTS)
def test_anonymous_callers_are_refused(client: TestClient, path: str) -> None:
    assert client.get(path).status_code == 401


@pytest.mark.parametrize("path", ENDPOINTS)
def test_a_doctor_is_refused(client: TestClient, doctor_user: User, path: str) -> None:
    assert client.get(path, headers=auth_header(doctor_user)).status_code == 403


@pytest.mark.parametrize("path", ENDPOINTS)
def test_an_administrator_may_read(client: TestClient, admin_user: User, path: str) -> None:
    assert client.get(path, headers=auth_header(admin_user)).status_code == 200


def test_the_scraper_token_reads_prometheus_text(client: TestClient, scraper_token: str) -> None:
    client.get("/api/v1/health")  # at least one request series exists

    response = client.get(
        "/api/v1/metrics/prometheus", headers={"Authorization": f"Bearer {scraper_token}"}
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain; version=0.0.4")
    body = response.text
    assert "# TYPE mediflow_http_request_duration_seconds histogram" in body
    assert 'route="/api/v1/health"' in body


def test_a_wrong_scraper_token_is_refused(client: TestClient, scraper_token: str) -> None:
    response = client.get(
        "/api/v1/metrics/prometheus", headers={"Authorization": f"Bearer {scraper_token}-wrong"}
    )

    assert response.status_code == 401


def test_the_scraper_token_is_disabled_while_unset(client: TestClient) -> None:
    assert get_settings().metrics_token == ""
    response = client.get("/api/v1/metrics", headers={"Authorization": "Bearer "})

    assert response.status_code == 401


def test_knowledge_health_detail_is_for_operators_only(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    from tests.test_rag_api import _runtime

    app.state.rag_runtime = _runtime()
    try:
        anonymous = client.get("/api/v1/knowledge/health").json()
        doctor = client.get("/api/v1/knowledge/health", headers=auth_header(doctor_user)).json()
        admin = client.get("/api/v1/knowledge/health", headers=auth_header(admin_user)).json()
    finally:
        app.state.rag_runtime = None

    # Probes keep the overall status; infrastructure detail is operator-only.
    assert anonymous == {"status": "ok", "backends": []}
    assert doctor["backends"] == []
    assert admin["status"] == "ok"
    assert {backend["name"] for backend in admin["backends"]} >= {"qdrant", "elasticsearch"}
