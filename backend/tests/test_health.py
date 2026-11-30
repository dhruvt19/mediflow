"""Health check endpoint tests."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.models.user import User
from tests.conftest import auth_header


def test_health_check_returns_ok(client: TestClient) -> None:
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["app_name"]
    assert body["environment"] == "test"


def test_metrics_are_scoped_to_this_process(client: TestClient, admin_user: User) -> None:
    # AUD-028: metrics are no longer public; an administrator may read them.
    response = client.get("/api/v1/metrics", headers=auth_header(admin_user))

    assert response.status_code == 200
    body = response.json()
    assert body["scope"] == "single_process"
    assert isinstance(body["series"], list)
