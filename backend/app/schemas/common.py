"""Shared response schemas used across API endpoints."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ErrorResponse(BaseModel):
    """The single, consistent error envelope returned for every 4xx/5xx."""

    error_code: str = Field(description="Stable, machine-readable error identifier.")
    message: str = Field(description="Human-readable, client-safe error message.")
    correlation_id: str = Field(description="Correlation id for tracing this request server-side.")
    details: Any | None = Field(default=None, description="Optional structured error details.")


class HealthResponse(BaseModel):
    """Response body for the health check endpoint."""

    status: str = "ok"
    app_name: str
    environment: str
