"""HTTP surface of the model server.

* ``POST /v1/embed``  ``{texts, kind}`` -> ``{model, dimension, vectors}``
* ``POST /v1/rerank`` ``{query, passages}`` -> ``{model, scores}`` (input order)
* ``GET /healthz`` liveness, ``GET /readyz`` readiness (models loaded)

``/v1/*`` needs ``Authorization: Bearer <MODEL_SERVER_TOKEN>``, checked in
constant time before the body is read. Bodies are bounded in bytes before
parsing and in texts and characters after it (413). Overload and loading are
503 with ``Retry-After``. Responses and logs never contain request text.
"""

from __future__ import annotations

import hmac
import time
from collections.abc import AsyncIterator, Iterator, Sequence
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette import status
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.logging import get_logger
from app.core.payload_limits import RequestBodyLimitMiddleware
from app.model_server.host import (
    ModelHost,
    ModelInferenceError,
    ModelsBusyError,
    ModelsNotReadyError,
    ModelState,
)
from app.model_server.schemas import (
    EmbedRequest,
    EmbedResponse,
    ErrorResponse,
    RerankRequest,
    RerankResponse,
)
from app.model_server.settings import ModelServerSettings

logger = get_logger(__name__)

#: Paths that need the bearer token; health probes stay open for orchestrators.
PROTECTED_PREFIX = "/v1/"


class RequestTooLargeError(Exception):
    """A request exceeds the configured text or character bounds (413)."""


@dataclass(frozen=True, slots=True)
class RequestBounds:
    max_texts: int
    max_text_chars: int
    max_request_chars: int

    @classmethod
    def from_settings(cls, settings: ModelServerSettings) -> RequestBounds:
        return cls(
            max_texts=settings.model_server_max_texts,
            max_text_chars=settings.model_server_max_text_chars,
            max_request_chars=settings.model_server_max_request_chars,
        )

    def check(self, texts: Sequence[str], *, query: str | None = None) -> int:
        """Raise ``RequestTooLargeError`` beyond a bound; return the characters carried."""

        if len(texts) > self.max_texts:
            raise RequestTooLargeError(f"At most {self.max_texts} texts are allowed per request.")
        lengths = [len(text) for text in texts]
        if query is not None:
            lengths.append(len(query))
        if max(lengths, default=0) > self.max_text_chars:
            raise RequestTooLargeError(
                f"Each text may have at most {self.max_text_chars} characters."
            )
        total = sum(lengths)
        if total > self.max_request_chars:
            raise RequestTooLargeError(
                f"A request may carry at most {self.max_request_chars} characters."
            )
        return total


class BearerTokenMiddleware:
    """Refuse ``/v1/*`` without the bearer token, before routing or body parsing."""

    def __init__(self, app: ASGIApp, *, token: str) -> None:
        if not token:
            raise ValueError("BearerTokenMiddleware needs a token.")
        self.app = app
        self._token = token.encode("utf-8")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or not str(scope.get("path", "")).startswith(PROTECTED_PREFIX)
            or self._authorized(scope)
        ):
            await self.app(scope, receive, send)
            return
        response = _error(
            status.HTTP_401_UNAUTHORIZED,
            "unauthorized",
            "A valid bearer token is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
        await response(scope, receive, send)

    def _authorized(self, scope: Scope) -> bool:
        header = b""
        for name, value in scope.get("headers", ()):
            if name == b"authorization":
                header = value
                break
        scheme, _, credentials = header.partition(b" ")
        # compare_digest runs in time independent of where the values differ.
        return scheme.lower() == b"bearer" and hmac.compare_digest(credentials.strip(), self._token)


def _error(
    status_code: int,
    error_code: str,
    message: str,
    *,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body = ErrorResponse(error_code=error_code, message=message)
    return JSONResponse(status_code=status_code, content=body.model_dump(), headers=headers)


@contextmanager
def _request_log(operation: str, *, texts: int, characters: int) -> Iterator[None]:
    """One line per inference request: counts, outcome and latency, never text."""

    started = time.perf_counter()
    outcome = "error"
    try:
        yield
        outcome = "ok"
    except ModelsBusyError:
        outcome = "busy"
        raise
    except ModelsNotReadyError:
        outcome = "not_ready"
        raise
    finally:
        logger.info(
            "Model server request",
            extra={
                "event": "model_server.request",
                "operation": operation,
                "outcome": outcome,
                "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                "text_count": texts,
                "character_count": characters,
            },
        )


def create_app(
    settings: ModelServerSettings,
    *,
    host: ModelHost | None = None,
    load_on_startup: bool = True,
) -> FastAPI:
    """Build the model-server application around ``host`` (built from settings by default)."""

    models = host if host is not None else ModelHost.from_settings(settings)
    bounds = RequestBounds.from_settings(settings)
    retry_after = {"Retry-After": str(settings.model_server_retry_after_seconds)}

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        if load_on_startup and models.state is ModelState.LOADING:
            models.start_loading()
        yield

    application = FastAPI(
        title="MediFlow model server",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    application.state.models = models
    # Starlette runs the last-added middleware first: authentication, then the
    # byte limit, then routing and parsing.
    application.add_middleware(RequestBodyLimitMiddleware, default_limit=settings.max_body_bytes)
    if settings.authentication_required:
        application.add_middleware(BearerTokenMiddleware, token=settings.model_server_token)
    else:
        logger.warning(
            "Model server authentication is disabled (no MODEL_SERVER_TOKEN)",
            extra={"event": "model_server.unauthenticated"},
        )

    @application.exception_handler(RequestValidationError)
    async def invalid_request(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Locations and error types only: pydantic's default body echoes the input.
        details = [
            {"loc": [str(part) for part in error.get("loc", ())], "type": str(error.get("type"))}
            for error in exc.errors()
        ]
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={
                "error_code": "validation_error",
                "message": "The request is invalid.",
                "details": details,
            },
        )

    @application.exception_handler(RequestTooLargeError)
    async def too_large(_: Request, exc: RequestTooLargeError) -> JSONResponse:
        return _error(status.HTTP_413_CONTENT_TOO_LARGE, "request_too_large", str(exc))

    @application.exception_handler(ModelsBusyError)
    async def busy(_: Request, __: ModelsBusyError) -> JSONResponse:
        return _error(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "models_busy",
            "The models are busy; retry after the indicated delay.",
            headers=retry_after,
        )

    @application.exception_handler(ModelsNotReadyError)
    async def not_ready(_: Request, exc: ModelsNotReadyError) -> JSONResponse:
        loading = exc.state is ModelState.LOADING
        return _error(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "models_loading" if loading else "models_unavailable",
            "The models are still loading." if loading else "The models failed to load.",
            headers=retry_after if loading else None,
        )

    @application.exception_handler(ModelInferenceError)
    async def inference_failed(_: Request, __: ModelInferenceError) -> JSONResponse:
        return _error(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "inference_failed",
            "The model could not process the request.",
        )

    @application.post("/v1/embed", response_model=EmbedResponse)
    def embed(payload: EmbedRequest) -> EmbedResponse:
        characters = bounds.check(payload.texts)
        with _request_log(f"embed.{payload.kind}", texts=len(payload.texts), characters=characters):
            vectors = models.embed(list(payload.texts), payload.kind)
        return EmbedResponse(
            model=models.embedding_model, dimension=models.embedding_dimension, vectors=vectors
        )

    @application.post("/v1/rerank", response_model=RerankResponse)
    def rerank(payload: RerankRequest) -> RerankResponse:
        characters = bounds.check(payload.passages, query=payload.query)
        with _request_log("rerank", texts=len(payload.passages), characters=characters):
            scores = models.rerank(payload.query, list(payload.passages))
        return RerankResponse(model=models.reranker_model, scores=scores)

    # Probes are async: they must answer even when every worker thread is busy
    # with inference.
    @application.get("/healthz")
    async def healthz() -> JSONResponse:
        failed = models.state is ModelState.FAILED
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE if failed else status.HTTP_200_OK,
            content={"status": "failed" if failed else "ok"},
        )

    @application.get("/readyz")
    async def readyz() -> JSONResponse:
        state = models.state
        if state is ModelState.READY:
            return JSONResponse(status_code=status.HTTP_200_OK, content={"status": "ready"})
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": state.value},
            headers=retry_after if state is ModelState.LOADING else None,
        )

    return application
