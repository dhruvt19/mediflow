"""Application-level exception hierarchy and centralized error handling.

Business/domain code should raise one of the exceptions defined here instead
of a raw ``HTTPException`` or a generic ``Exception``. Handlers registered by
:func:`register_exception_handlers` translate every raised exception —
whether ours, FastAPI's own validation errors, or anything unexpected — into
the single consistent error envelope described in the project specification:
``{ error_code, message, correlation_id }``.
"""

from __future__ import annotations

from starlette import status
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import get_logger
from app.schemas.common import ErrorResponse

logger = get_logger(__name__)


class AppError(Exception):
    """Base class for all expected, handled application errors.

    Attributes:
        status_code: HTTP status code to return.
        error_code: Stable, machine-readable identifier for API consumers.
        message: Human-readable, client-safe description of the problem.
    """

    status_code: int = status.HTTP_400_BAD_REQUEST
    error_code: str = "bad_request"

    def __init__(self, message: str, *, error_code: str | None = None) -> None:
        self.message = message
        if error_code is not None:
            self.error_code = error_code
        super().__init__(message)


class InvalidCredentialsError(AppError):
    status_code = status.HTTP_401_UNAUTHORIZED
    error_code = "invalid_credentials"

    def __init__(self, message: str = "Incorrect email or password.") -> None:
        super().__init__(message)


class InactiveUserError(AppError):
    status_code = status.HTTP_403_FORBIDDEN
    error_code = "inactive_user"

    def __init__(self, message: str = "This user account is inactive.") -> None:
        super().__init__(message)


class InvalidTokenError(AppError):
    status_code = status.HTTP_401_UNAUTHORIZED
    error_code = "invalid_token"

    def __init__(self, message: str = "Could not validate credentials.") -> None:
        super().__init__(message)


class NotAuthenticatedError(AppError):
    status_code = status.HTTP_401_UNAUTHORIZED
    error_code = "not_authenticated"

    def __init__(self, message: str = "Authentication is required.") -> None:
        super().__init__(message)


class PermissionDeniedError(AppError):
    status_code = status.HTTP_403_FORBIDDEN
    error_code = "permission_denied"

    def __init__(self, message: str = "You do not have permission to perform this action.") -> None:
        super().__init__(message)


class DuplicateEmailError(AppError):
    status_code = status.HTTP_409_CONFLICT
    error_code = "duplicate_email"

    def __init__(self, message: str = "A user with this email already exists.") -> None:
        super().__init__(message)


class UserNotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    error_code = "user_not_found"

    def __init__(self, message: str = "User not found.") -> None:
        super().__init__(message)


def _correlation_id_from(request) -> str:
    return getattr(request.state, "correlation_id", "unknown")


def register_exception_handlers(app) -> None:  # noqa: ANN001 - FastAPI app, avoid import cycle
    """Register all exception handlers on the given FastAPI application."""

    from fastapi.exceptions import RequestValidationError
    from fastapi.responses import JSONResponse

    @app.exception_handler(AppError)
    async def handle_app_error(request, exc: AppError) -> JSONResponse:  # noqa: ANN001
        return JSONResponse(
            status_code=exc.status_code,
            content=ErrorResponse(
                error_code=exc.error_code,
                message=exc.message,
                correlation_id=_correlation_id_from(request),
            ).model_dump(),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request, exc: RequestValidationError) -> JSONResponse:  # noqa: ANN001
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=ErrorResponse(
                error_code="validation_error",
                message="The request contains invalid data.",
                correlation_id=_correlation_id_from(request),
                details=exc.errors(),
            ).model_dump(),
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(request, exc: StarletteHTTPException) -> JSONResponse:  # noqa: ANN001
        return JSONResponse(
            status_code=exc.status_code,
            content=ErrorResponse(
                error_code="http_error",
                message=str(exc.detail),
                correlation_id=_correlation_id_from(request),
            ).model_dump(),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request, exc: Exception) -> JSONResponse:  # noqa: ANN001
        # Never leak stack traces or internal details to the client. Log the
        # full exception server-side with the correlation id for debugging.
        correlation_id = _correlation_id_from(request)
        logger.exception("Unhandled exception (correlation_id=%s)", correlation_id)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=ErrorResponse(
                error_code="internal_server_error",
                message="An unexpected error occurred.",
                correlation_id=correlation_id,
            ).model_dump(),
        )
