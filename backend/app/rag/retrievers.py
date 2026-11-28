"""Semantic (Qdrant) and lexical (Elasticsearch BM25) retrievers."""

from __future__ import annotations

from app.core.exceptions import AppError, KnowledgeBackendUnavailableError
from app.core.observability import observed
from app.rag.contracts import EmbeddingClient, LexicalIndex, SemanticIndex
from app.rag.models import RetrievalFilters, RetrievedCandidate


class SemanticRetriever:
    def __init__(self, index: SemanticIndex, embeddings: EmbeddingClient) -> None:
        self._index = index
        self._embeddings = embeddings

    @property
    def embedding_model(self) -> str:
        """The model that embeds queries; the index must have been built with it."""

        return self._embeddings.model_name

    @property
    def embedding_dimension(self) -> int:
        return self._embeddings.dimension

    @observed("retrieval.qdrant")
    def retrieve(
        self, query: str, *, top_k: int, filters: RetrievalFilters
    ) -> list[RetrievedCandidate]:
        vector = self._embeddings.embed_query(query)
        try:
            return self._index.search(vector, top_k=top_k, filters=filters)
        except AppError:
            raise
        except Exception as exc:
            raise KnowledgeBackendUnavailableError("Qdrant is unavailable.") from exc


class LexicalRetriever:
    def __init__(self, index: LexicalIndex) -> None:
        self._index = index

    @observed("retrieval.elasticsearch")
    def retrieve(
        self, query: str, *, top_k: int, filters: RetrievalFilters
    ) -> list[RetrievedCandidate]:
        try:
            return self._index.search(query, top_k=top_k, filters=filters)
        except AppError:
            raise
        except Exception as exc:
            raise KnowledgeBackendUnavailableError("Elasticsearch is unavailable.") from exc
