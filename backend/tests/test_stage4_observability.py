"""The public metrics view contains bounded counters, never per-patient labels."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.endpoints.health import router
from app.core.observability import OperationalMetrics


def test_metrics_snapshot_reports_process_scope_and_totals() -> None:
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    registry = OperationalMetrics()
    registry.record("api.request", "success", "none", 12)
    registry.record("api.request", "success", "none", 8)
    app.state.operational_metrics = registry
    response = TestClient(app).get("/api/v1/metrics")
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
