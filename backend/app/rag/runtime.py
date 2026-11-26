"""Process-scoped RAG clients (Qdrant, Elasticsearch, embedding, reranker).

Mirrors ``GraphRuntime``: created once in FastAPI lifespan, stored on
``app.state``, closed on shutdown. Clients are reused; they are not
created per request. Construction does not require the backends to be
healthy so Phase 1-4 routes still start if Qdrant/ES are down.
"""

from __future__ import annotations

from elasticsearch import Elasticsearch
from qdrant_client import QdrantClient

from app.core.config import Settings
from app.core.exceptions import KnowledgeNotInitializedError
from app.core.logging import get_logger
from app.core.observability import observed
from app.rag.embeddings import SentenceTransformerEmbeddingService
from app.rag.generations import GenerationRegistry, SqlGenerationRegistry
from app.rag.hybrid import HybridRetriever, fail_if_backend_unhealthy
from app.rag.infrastructure.elasticsearch_repository import ElasticsearchRepository
from app.rag.infrastructure.qdrant_repository import QdrantRepository
from app.rag.ingestion import IngestionService
from app.rag.models import BackendHealth, RetrievalFilters, RetrievalResult, RetrievalStrategy
from app.rag.reranker import CrossEncoderReranker
from app.rag.retrievers import LexicalRetriever, SemanticRetriever

logger = get_logger(__name__)


class RagRuntime:
    def __init__(
        self,
        *,
        qdrant_client: QdrantClient,
        elasticsearch_client: Elasticsearch,
        qdrant: QdrantRepository,
        elasticsearch: ElasticsearchRepository,
        embeddings: SentenceTransformerEmbeddingService,
        reranker: CrossEncoderReranker,
        retriever: HybridRetriever,
        ingestion: IngestionService,
        ingestion_qdrant_client: QdrantClient | None = None,
        ingestion_elasticsearch_client: Elasticsearch | None = None,
    ) -> None:
        self._qdrant_client = qdrant_client
        self._elasticsearch_client = elasticsearch_client
        self.qdrant = qdrant
        self.elasticsearch = elasticsearch
        self.embeddings = embeddings
        self.reranker = reranker
        self.retriever = retriever
        self.ingestion = ingestion
        self.generations = ingestion.generations
        self._ingestion_qdrant_client = ingestion_qdrant_client
        self._ingestion_elasticsearch_client = ingestion_elasticsearch_client

    @classmethod
    def create(
        cls, settings: Settings, *, generations: GenerationRegistry | None = None
    ) -> RagRuntime:
        timeout = settings.rag_request_timeout_seconds
        if generations is None:
            # The publication record lives in the application database.
            from app.db.session import SessionLocal

            generations = SqlGenerationRegistry(SessionLocal)
        qdrant_client = QdrantClient(
            url=settings.qdrant_url,
            api_key=settings.qdrant_api_key or None,
            timeout=timeout,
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
        embeddings = SentenceTransformerEmbeddingService(
            settings.embedding_model,
            dimension=settings.embedding_dimension,
        )
        reranker = CrossEncoderReranker(settings.reranker_model)
        retriever = HybridRetriever(
            SemanticRetriever(qdrant, embeddings),
            LexicalRetriever(elasticsearch),
            generations=generations,
            embedding_model=settings.embedding_model,
            embedding_dimension=settings.embedding_dimension,
            rrf_k=settings.rag_rrf_k,
            query_max_length=settings.rag_query_max_length,
            reranker=reranker,
            rerank_candidates=settings.rag_rerank_candidates,
            reranker_model=settings.reranker_model,
        )
        ingestion_qdrant_client = None
        ingestion_elasticsearch_client = None
        ingestion_qdrant = qdrant
        ingestion_elasticsearch = elasticsearch
        if settings.qdrant_ingestion_api_key:
            ingestion_qdrant_client = QdrantClient(
                url=settings.qdrant_url,
                api_key=settings.qdrant_ingestion_api_key,
                timeout=timeout,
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
            ingestion_qdrant, ingestion_elasticsearch, embeddings, generations=generations
        )
        logger.info("RagRuntime initialized", extra={"event": "rag.initialized"})
        return cls(
            qdrant_client=qdrant_client,
            elasticsearch_client=elasticsearch_client,
            qdrant=qdrant,
            elasticsearch=elasticsearch,
            embeddings=embeddings,
            reranker=reranker,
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
