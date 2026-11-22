"""Health check endpoint tests."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_health_check_returns_ok(client: TestClient) -> None:
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["app_name"]
    assert body["environment"] == "test"


def test_metrics_are_scoped_to_this_process(client: TestClient) -> None:
    response = client.get("/api/v1/metrics")

    assert response.status_code == 200
    body = response.json()
    assert body["scope"] == "single_process"
    assert isinstance(body["series"], list)
