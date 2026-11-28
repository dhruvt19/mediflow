"""Process-scoped RAG clients (Qdrant, Elasticsearch, embedding, reranker).

Mirrors ``GraphRuntime``: created once in FastAPI lifespan, stored on
``app.state``, closed on shutdown. Clients are reused; they are not
created per request. Construction does not require the backends to be
healthy so Phase 1-4 routes still start if Qdrant/ES are down.

Models (AUD-027): with ``MODEL_SERVER_URL`` set, embedding and reranking go to
the model-serving tier (``python -m app.model_server``) through one pooled
client; otherwise the models run in this process, pinned to
``EMBEDDING_MODEL_REVISION`` / ``RERANKER_MODEL_REVISION`` (AUD-051).
"""

from __future__ import annotations

from dataclasses import dataclass

from elasticsearch import Elasticsearch
from qdrant_client import QdrantClient
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import KnowledgeNotInitializedError
from app.core.logging import get_logger
from app.core.observability import observed
from app.rag.contracts import EmbeddingClient, RerankerClient
from app.rag.embeddings import SentenceTransformerEmbeddingService
from app.rag.generations import ActiveGenerationCache, GenerationRegistry
from app.rag.hybrid import HybridRetriever, fail_if_backend_unhealthy
from app.rag.infrastructure.elasticsearch_repository import ElasticsearchRepository
from app.rag.infrastructure.qdrant_repository import QdrantRepository
from app.rag.ingestion import IngestionService
from app.rag.models import BackendHealth, RetrievalFilters, RetrievalResult, RetrievalStrategy
from app.rag.remote_models import ModelServerClient, RemoteEmbeddingService, RemoteReranker
from app.rag.reranker import CrossEncoderReranker
from app.rag.retrievers import LexicalRetriever, SemanticRetriever

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class RetrievalModels:
    """The embedding and reranker clients, and the HTTP client they share when remote."""

    embeddings: EmbeddingClient
    reranker: RerankerClient
    model_server: ModelServerClient | None = None

    def close(self) -> None:
        if self.model_server is not None:
            self.model_server.close()


def create_model_clients(settings: Settings) -> RetrievalModels:
    """The retrieval models: remote when a model server is configured, else in-process."""

    if settings.model_server_url:
        client = ModelServerClient(
            settings.model_server_url,
            token=settings.model_server_token,
            timeout_seconds=settings.model_server_timeout_seconds,
        )
        logger.info(
            "Retrieval models served by the model-serving tier",
            extra={"event": "rag.models.remote", "model": settings.embedding_model},
        )
        return RetrievalModels(
            embeddings=RemoteEmbeddingService(
                client,
                model_name=settings.embedding_model,
                dimension=settings.embedding_dimension,
            ),
            reranker=RemoteReranker(client, model_name=settings.reranker_model),
            model_server=client,
        )
    embeddings = SentenceTransformerEmbeddingService(
        settings.embedding_model,
        dimension=settings.embedding_dimension,
        max_concurrent=settings.rag_max_concurrent_inferences,
        query_cache_size=settings.rag_query_embedding_cache_size,
        timeout_seconds=settings.rag_request_timeout_seconds,
        revision=settings.embedding_model_revision,
        local_files_only=settings.rag_models_local_files_only,
    )
    reranker = CrossEncoderReranker(
        settings.reranker_model,
        max_concurrent=settings.rag_max_concurrent_inferences,
        timeout_seconds=settings.rag_request_timeout_seconds,
        revision=settings.reranker_model_revision,
        local_files_only=settings.rag_models_local_files_only,
    )
    return RetrievalModels(embeddings=embeddings, reranker=reranker)


class RagRuntime:
    def __init__(
        self,
        *,
        qdrant_client: QdrantClient,
        elasticsearch_client: Elasticsearch,
        qdrant: QdrantRepository,
        elasticsearch: ElasticsearchRepository,
        models: RetrievalModels,
        retriever: HybridRetriever,
        ingestion: IngestionService,
        ingestion_qdrant_client: QdrantClient | None = None,
        ingestion_elasticsearch_client: Elasticsearch | None = None,
    ) -> None:
        self._qdrant_client = qdrant_client
        self._elasticsearch_client = elasticsearch_client
        self.qdrant = qdrant
        self.elasticsearch = elasticsearch
        self._models = models
        self.embeddings = models.embeddings
        self.reranker = models.reranker
        self.retriever = retriever
        self.ingestion = ingestion
        self._ingestion_qdrant_client = ingestion_qdrant_client
        self._ingestion_elasticsearch_client = ingestion_elasticsearch_client

    @classmethod
    def create(cls, settings: Settings) -> RagRuntime:
        timeout = settings.rag_request_timeout_seconds
        qdrant_client = QdrantClient(
            url=settings.qdrant_url,
            api_key=settings.qdrant_api_key or None,
            # qdrant-client annotates ``timeout`` as int but hands it to httpx,
            # which takes fractional seconds; the configured value is a float.
            timeout=timeout,  # type: ignore[arg-type]
            check_compatibility=True,
        )
        elasticsearch_client = Elasticsearch(
            settings.elasticsearch_url,
            basic_auth=(
                (settings.elasticsearch_username, settings.elasticsearch_password)
                if settings.elasticsearch_username and settings.elasticsearch_password
                else None
            ),
            request_timeout=timeout,
        )
        qdrant = QdrantRepository(
            qdrant_client,
            collection_name=settings.qdrant_collection,
            vector_size=settings.embedding_dimension,
        )
        elasticsearch = ElasticsearchRepository(
            elasticsearch_client,
            index_name=settings.elasticsearch_index,
        )
        models = create_model_clients(settings)
        embeddings, reranker = models.embeddings, models.reranker
        # AUD-021: retrieval reads the live generation from PostgreSQL (cached).
        from app.db import session as app_db_session

        def generation_session() -> Session:
            # Resolved per call, so a test or worker that rebinds SessionLocal is honoured.
            return app_db_session.SessionLocal()

        generations = GenerationRegistry(generation_session)
        active_generation = ActiveGenerationCache(generations)
        retriever = HybridRetriever(
            SemanticRetriever(qdrant, embeddings),
            LexicalRetriever(elasticsearch),
            embedding_model=settings.embedding_model,
            embedding_dimension=settings.embedding_dimension,
            rrf_k=settings.rag_rrf_k,
            query_max_length=settings.rag_query_max_length,
            reranker=reranker,
            rerank_candidates=settings.rag_rerank_candidates,
            reranker_model=settings.reranker_model,
            min_rerank_score=settings.rag_min_rerank_score,
        )
        retriever.follow_generation(active_generation.current)
        ingestion_qdrant_client = None
        ingestion_elasticsearch_client = None
        ingestion_qdrant = qdrant
        ingestion_elasticsearch = elasticsearch
        if settings.qdrant_ingestion_api_key:
            ingestion_qdrant_client = QdrantClient(
                url=settings.qdrant_url,
                api_key=settings.qdrant_ingestion_api_key,
                # qdrant-client annotates ``timeout`` as int but hands it to httpx,
                # which takes fractional seconds; the configured value is a float.
                timeout=timeout,  # type: ignore[arg-type]
                check_compatibility=True,
            )
            ingestion_qdrant = QdrantRepository(
                ingestion_qdrant_client,
                collection_name=settings.qdrant_collection,
                vector_size=settings.embedding_dimension,
            )
        if settings.elasticsearch_ingestion_username:
            ingestion_elasticsearch_client = Elasticsearch(
                settings.elasticsearch_url,
                basic_auth=(
                    settings.elasticsearch_ingestion_username,
                    settings.elasticsearch_ingestion_password,
                ),
                request_timeout=timeout,
            )
            ingestion_elasticsearch = ElasticsearchRepository(
                ingestion_elasticsearch_client,
                index_name=settings.elasticsearch_index,
            )
        ingestion = IngestionService(
            ingestion_qdrant,
            ingestion_elasticsearch,
            embeddings,
            generations=generations,
            on_activated=active_generation.invalidate,
        )
        logger.info("RagRuntime initialized", extra={"event": "rag.initialized"})
        return cls(
            qdrant_client=qdrant_client,
            elasticsearch_client=elasticsearch_client,
            qdrant=qdrant,
            elasticsearch=elasticsearch,
            models=models,
            retriever=retriever,
            ingestion=ingestion,
            ingestion_qdrant_client=ingestion_qdrant_client,
            ingestion_elasticsearch_client=ingestion_elasticsearch_client,
        )

    def close(self) -> None:
        for client in (self._ingestion_qdrant_client, self._ingestion_elasticsearch_client):
            if client is not None:
                try:
                    client.close()
                except Exception:
                    logger.warning(
                        "Ingestion client close failed",
                        extra={"event": "rag.ingestion.close_failed"},
                    )
        try:
            self._qdrant_client.close()
        except Exception:
            logger.warning("Error closing Qdrant client", extra={"event": "qdrant.close_failed"})
        try:
            self._elasticsearch_client.close()
        except Exception:
            logger.warning(
                "Error closing Elasticsearch client",
                extra={"event": "elasticsearch.close_failed"},
            )
        try:
            self._models.close()
        except Exception:  # noqa: BLE001 - shutdown continues  # pylint: disable=broad-exception-caught
            logger.warning(
                "Error closing the model server client",
                extra={"event": "model_server.close_failed"},
            )

    def health(self) -> tuple[BackendHealth, BackendHealth]:
        return self.qdrant.health(), self.elasticsearch.health()

    def require_backends(self) -> None:
        qdrant, elasticsearch = self.health()
        fail_if_backend_unhealthy(qdrant.reachable, elasticsearch.reachable)
        if not qdrant.initialized or not elasticsearch.initialized:
            raise KnowledgeNotInitializedError()

    @observed("retrieval.hybrid")
    def retrieve(
        self,
        query: str,
        *,
        top_k: int,
        filters: RetrievalFilters | None = None,
        strategy: RetrievalStrategy = "hybrid",
        candidate_k: int | None = None,
        rerank: bool = True,
    ) -> RetrievalResult:
        self.require_backends()
        return self.retriever.retrieve(
            query,
            top_k=top_k,
            filters=filters,
            strategy=strategy,
            candidate_k=candidate_k,
            rerank=rerank,
        )
