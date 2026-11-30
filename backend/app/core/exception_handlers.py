"""HTTP exception handlers: map domain errors to safe JSON responses.

Split from ``app.core.exceptions``, which defines the errors, so each module
stays cohesive. Install them with :func:`register_exception_handlers`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from starlette import status
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.exceptions import AppError, ConcurrentModificationError
from app.core.logging import get_logger
from app.core.validation_errors import safe_validation_details
from app.schemas.common import ErrorResponse

if TYPE_CHECKING:
    from fastapi import FastAPI
    from starlette.requests import Request

logger = get_logger(__name__)


def _correlation_id_from(request: Request) -> str:
    return cast(str, getattr(request.state, "correlation_id", "unknown"))


def register_exception_handlers(app: FastAPI) -> None:
    """Register all exception handlers on the given FastAPI application."""

    from fastapi.exceptions import RequestValidationError
    from fastapi.responses import JSONResponse

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        from app.core.observability import error_category

        request.state.error_category = error_category(exc)
        return JSONResponse(
            headers={"Retry-After": str(exc.retry_after), "Cache-Control": "no-store"}
            if hasattr(exc, "retry_after")
            else None,
            status_code=exc.status_code,
            content=ErrorResponse(
                error_code=exc.error_code,
                message=exc.message,
                correlation_id=_correlation_id_from(request),
            ).model_dump(),
        )

    from sqlalchemy.orm.exc import StaleDataError

    @app.exception_handler(StaleDataError)
    async def handle_stale_version(request: Request, _exc: StaleDataError) -> JSONResponse:
        # A versioned UPDATE matched no row: another request saved first
        # (AUD-050). Same response as the explicit version check.
        return await handle_app_error(request, ConcurrentModificationError())

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        sanitized_errors = safe_validation_details(list(exc.errors()), exc.body)
        request.state.error_category = "validation"
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=ErrorResponse(
                error_code="validation_error",
                message="The request contains invalid data.",
                correlation_id=_correlation_id_from(request),
                details=sanitized_errors,
            ).model_dump(),
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=ErrorResponse(
                error_code="http_error",
                message=str(exc.detail),
                correlation_id=_correlation_id_from(request),
            ).model_dump(),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        # Emit safe diagnostics once; lower observed boundaries may already
        # have recorded this failure. Never serialize an exception chain.
        correlation_id = _correlation_id_from(request)
        chain: BaseException | None = exc
        logged = False
        while chain is not None:
            logged = logged or getattr(chain, "_telemetry_logged", False)
            chain = chain.__cause__
        if not logged:
            logger.error(
                "Unhandled exception",
                extra={
                    "event": "request.unexpected_error",
                    "correlation_id": correlation_id,
                    "error_type": type(exc).__name__,
                    "error_category": "internal",
                },
            )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=ErrorResponse(
                error_code="internal_server_error",
                message="An unexpected error occurred.",
                correlation_id=correlation_id,
            ).model_dump(),
        )
