"""The metrics view contains bounded counters, never per-patient labels.

Reading it needs the scraper token or an administrator (AUD-028).
"""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.endpoints.health import router
from app.core.config import get_settings
from app.core.observability import OperationalMetrics


def test_metrics_snapshot_reports_process_scope_and_totals() -> None:
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    registry = OperationalMetrics()
    registry.record("api.request", "success", "none", 12)
    registry.record("api.request", "success", "none", 8)
    app.state.operational_metrics = registry
    token = "scraper-token-" + "s" * 32
    configured = get_settings().model_copy(update={"metrics_token": token})
    app.dependency_overrides[get_settings] = lambda: configured
    response = TestClient(app).get("/api/v1/metrics", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json() == {
        "scope": "single_process",
        "series": [
            {
                "operation": "api.request",
                "outcome": "success",
                "category": "none",
                "count": 2,
                "duration_ms_total": 20,
            }
        ],
    }
