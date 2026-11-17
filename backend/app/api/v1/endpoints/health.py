"""Health check endpoint — no authentication required."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.core.config import Settings, get_settings
from app.core.traffic import TrafficUnavailable, get_traffic_controls
from app.schemas.common import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/ready")
def usage_readiness() -> dict[str, str]:
    controls = get_traffic_controls()
    if controls is None:
        if get_settings().app_env.value in {"production", "staging"}:
            raise TrafficUnavailable()
        return {"usage_controls": "disabled"}
    if not controls.readiness():
        raise TrafficUnavailable()
    return {"usage_controls": "ready", "enforcement_scope": "single_host"}


@router.get("/health", response_model=HealthResponse)
def health_check(settings: Settings = Depends(get_settings)) -> HealthResponse:
    """Report basic liveness information about the running application."""

    return HealthResponse(
        status="ok", app_name=settings.app_name, environment=settings.app_env.value
    )
