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
    ) -> None:
        self._qdrant_client = qdrant_client
        self._elasticsearch_client = elasticsearch_client
        self.qdrant = qdrant
        self.elasticsearch = elasticsearch
        self.embeddings = embeddings
        self.reranker = reranker
        self.retriever = retriever
        self.ingestion = ingestion

    @classmethod
    def create(cls, settings: Settings) -> RagRuntime:
        timeout = settings.rag_request_timeout_seconds
        qdrant_client = QdrantClient(
            url=settings.qdrant_url,
            timeout=timeout,
            check_compatibility=True,
        )
        elasticsearch_client = Elasticsearch(
            settings.elasticsearch_url,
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
            embedding_model=settings.embedding_model,
            embedding_dimension=settings.embedding_dimension,
            rrf_k=settings.rag_rrf_k,
            query_max_length=settings.rag_query_max_length,
            reranker=reranker,
            rerank_candidates=settings.rag_rerank_candidates,
            reranker_model=settings.reranker_model,
        )
        ingestion = IngestionService(qdrant, elasticsearch, embeddings)
        logger.info(
            "RagRuntime initialized (qdrant=%s, elasticsearch=%s, embedding_model=%s)",
            settings.qdrant_url,
            settings.elasticsearch_url,
            settings.embedding_model,
        )
        return cls(
            qdrant_client=qdrant_client,
            elasticsearch_client=elasticsearch_client,
            qdrant=qdrant,
            elasticsearch=elasticsearch,
            embeddings=embeddings,
            reranker=reranker,
            retriever=retriever,
            ingestion=ingestion,
        )

    def close(self) -> None:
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
