"""Liveness and readiness (public) and operational metrics (protected, AUD-028)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import PlainTextResponse

from app.core.config import Settings, get_settings
from app.core.exceptions import DatabaseUnavailableError
from app.core.observability import metrics
from app.core.prometheus import CONTENT_TYPE, PrometheusExposition
from app.core.traffic import TrafficUnavailable, get_traffic_controls
from app.dependencies.metrics_access import require_metrics_reader
from app.schemas.common import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/ready")
def usage_readiness(request: Request) -> dict[str, str]:
    readiness: dict[str, str] = {}
    graph_runtime = getattr(request.app.state, "graph_runtime", None)
    if graph_runtime is not None:
        if not graph_runtime.database_ready():
            raise DatabaseUnavailableError()
        readiness["database"] = "ready"
    controls = get_traffic_controls()
    if controls is None:
        if get_settings().app_env.value in {"production", "staging"}:
            raise TrafficUnavailable()
        return {**readiness, "usage_controls": "disabled"}
    if not controls.readiness():
        raise TrafficUnavailable()
    return {**readiness, "usage_controls": "ready", "enforcement_scope": "single_host"}


@router.get("/metrics", dependencies=[Depends(require_metrics_reader)])
def process_metrics(request: Request) -> dict[str, object]:
    """This process's counters as JSON (not a cluster total). Scraper token or admin."""

    registry = getattr(request.app.state, "operational_metrics", metrics)
    series = [
        {
            "operation": operation,
            "outcome": outcome,
            "category": category,
            "count": measurement.count,
            "duration_ms_total": measurement.duration_ms_total,
        }
        for (operation, outcome, category), measurement in sorted(registry.snapshot().items())
    ]
    return {"scope": "single_process", "series": series}


@router.get(
    "/metrics/prometheus",
    dependencies=[Depends(require_metrics_reader)],
    response_class=PlainTextResponse,
)
def prometheus_metrics() -> PlainTextResponse:
    """This process's metrics in Prometheus text format 0.0.4, with histograms."""

    return PlainTextResponse(PrometheusExposition().render(), media_type=CONTENT_TYPE)


@router.get("/health", response_model=HealthResponse)
def health_check(settings: Settings = Depends(get_settings)) -> HealthResponse:
    """Report basic liveness information about the running application."""

    return HealthResponse(
        status="ok", app_name=settings.app_name, environment=settings.app_env.value
    )
