"""Keep browser error responses readable without losing request correlation."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import create_app
from app.schemas.resource_budgets import MAX_CLINICAL_BODY_BYTES


def test_payload_rejection_has_cors_and_correlation_headers() -> None:
    origin = get_settings().backend_cors_origins[0]
    client = TestClient(create_app())
    try:
        response = client.post(
            "/api/v1/patient-intake",
            content=b"x" * (MAX_CLINICAL_BODY_BYTES + 1),
            headers={"Origin": origin, "X-Correlation-ID": "stage2-cors-budget"},
        )
        assert response.status_code == 413
        assert response.headers["access-control-allow-origin"] == origin
        assert response.headers["x-correlation-id"] == "stage2-cors-budget"
        assert response.json()["correlation_id"] == "stage2-cors-budget"
        assert "X-Correlation-ID" in response.headers["access-control-expose-headers"]
    finally:
        client.close()


def test_preflight_retains_correlation_id() -> None:
    origin = get_settings().backend_cors_origins[0]
    client = TestClient(create_app())
    try:
        response = client.options(
            "/api/v1/patient-intake",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "POST",
                "X-Correlation-ID": "stage2-cors-preflight",
            },
        )
        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == origin
        assert response.headers["x-correlation-id"] == "stage2-cors-preflight"
    finally:
        client.close()
