"""FastAPI application entrypoint.

Run locally with:

    uvicorn app.main:app --reload --no-proxy-headers
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import ExitStack, asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging, get_logger
from app.core.middleware import correlation_id_middleware
from app.core.observability import metrics
from app.core.payload_limits import ClinicalPayloadLimitMiddleware
from app.core.traffic_middleware import TrafficLimitMiddleware
from app.db.startup import verify_database_at_head
from app.mcp.runtime import MediFlowMcpRuntime
from app.orchestration.runtime import GraphRuntime
from app.rag.runtime import RagRuntime
from app.services.knowledge_retrieval_service import KnowledgeRetrievalApplicationService

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    """Application-scoped resource lifecycle (Phase 3, spec Sections 10,
    18-19, 53).

    ``GraphRuntime`` owns LangGraph's PostgreSQL connection pool and
    checkpointer — process-scoped infrastructure created exactly once here
    and torn down on shutdown, never per-request and never a bare
    module-level global. It is reached via ``request.app.state`` and the
    ``get_graph_runtime`` dependency, not a mutable global variable.
    """

    settings = get_settings()
    identity = verify_database_at_head(settings.database_url)
    logger.info("Database verified for startup", extra=identity.as_log_extra())
    application.state.mcp_runtime = MediFlowMcpRuntime.create(settings)
    with ExitStack() as cleanup:
        rag_runtime = RagRuntime.create(settings)
        cleanup.callback(rag_runtime.close)
        application.state.rag_runtime = rag_runtime
        graph_runtime = GraphRuntime.create(
            settings.database_url,
            knowledge_app_service=KnowledgeRetrievalApplicationService(rag_runtime),
        )
        cleanup.callback(graph_runtime.close)
        application.state.graph_runtime = graph_runtime
        yield


def create_app() -> FastAPI:
    """Application factory.

    Building the app in a factory (rather than only at import time) keeps
    startup wiring explicit and makes it easy for tests to construct an app
    against different settings if that's ever needed.
    """

    settings = get_settings()
    configure_logging(settings.log_level)

    application = FastAPI(
        title=settings.app_name,
        description=(
            "MediFlow backend API — Phase 9: in-process MCP tool access over "
            "existing clinical services. Agents stay on the Phase 6 prompt path."
        ),
        version="0.1.0",
        lifespan=lifespan,
    )
    application.state.operational_metrics = metrics

    application.add_middleware(TrafficLimitMiddleware)
    application.add_middleware(ClinicalPayloadLimitMiddleware)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.backend_cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Retry-After", "X-Correlation-ID"],
    )
    # Transparent tracing remains outside CORS so preflight responses retain an ID.
    application.middleware("http")(correlation_id_middleware)

    register_exception_handlers(application)

    application.include_router(api_router)

    return application


app = create_app()
