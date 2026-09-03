"""FastAPI application entrypoint.

Run locally with:

    uvicorn app.main:app --reload
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import correlation_id_middleware


def create_app() -> FastAPI:
    """Application factory.

    Building the app in a factory (rather than only at import time) keeps
    startup wiring explicit and makes it easy for tests to construct an app
    against different settings if that's ever needed.
    """

    settings = get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(
        title=settings.app_name,
        description="MediFlow backend API — Phase 1: Foundation & Core Data Layer.",
        version="0.1.0",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.backend_cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.middleware("http")(correlation_id_middleware)

    register_exception_handlers(app)

    app.include_router(api_router)

    return app


app = create_app()
