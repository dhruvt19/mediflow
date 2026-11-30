"""Phase 5 knowledge retrieval API — retrieval only, no LLM."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from app.core.exceptions import KnowledgeBackendUnavailableError
from app.dependencies.metrics_access import is_metrics_reader
from app.dependencies.rbac import require_any_role
from app.models.user import User
from app.rag.runtime import RagRuntime
from app.schemas.knowledge import (
    KnowledgeBackendHealthPublic,
    KnowledgeHealthResponse,
    KnowledgeRetrieveRequest,
    KnowledgeRetrieveResponse,
)
from app.services.knowledge_retrieval_service import KnowledgeRetrievalApplicationService

router = APIRouter(prefix="/knowledge", tags=["knowledge"])


def get_rag_runtime(request: Request) -> RagRuntime:
    runtime: RagRuntime | None = getattr(request.app.state, "rag_runtime", None)
    if runtime is None:
        raise KnowledgeBackendUnavailableError("The knowledge retrieval runtime is not available.")
    return runtime


def get_knowledge_service(
    runtime: RagRuntime = Depends(get_rag_runtime),
) -> KnowledgeRetrievalApplicationService:
    return KnowledgeRetrievalApplicationService(runtime)


@router.get("/health", response_model=KnowledgeHealthResponse)
def knowledge_health(
    runtime: RagRuntime = Depends(get_rag_runtime),
    operator: bool = Depends(is_metrics_reader),
) -> KnowledgeHealthResponse:
    """Qdrant/Elasticsearch health. Independent of ``GET /api/v1/health``.

    Everyone gets the overall ``ok``/``degraded`` status (probes rely on it);
    per-backend detail is only for the metrics scraper or an administrator
    (AUD-028), since it describes the infrastructure.
    """

    backends = [
        KnowledgeBackendHealthPublic(
            name=item.name,
            reachable=item.reachable,
            configured=item.configured,
            initialized=item.initialized,
            detail=item.detail,
        )
        for item in runtime.health()
    ]
    status = "ok" if all(item.reachable for item in backends) else "degraded"
    return KnowledgeHealthResponse(status=status, backends=backends if operator else [])


@router.post("/retrieve", response_model=KnowledgeRetrieveResponse)
def retrieve_knowledge(
    payload: KnowledgeRetrieveRequest,
    current_user: User = Depends(require_any_role),
    service: KnowledgeRetrievalApplicationService = Depends(get_knowledge_service),
) -> KnowledgeRetrieveResponse:
    """Hybrid knowledge retrieval over the synthetic hospital corpus."""

    _ = current_user
    result = service.retrieve(
        payload.query,
        top_k=payload.top_k,
        filters=payload.filters,
        strategy=payload.strategy,
        candidate_k=payload.candidate_k,
    )
    return KnowledgeRetrieveResponse.from_result(result)
