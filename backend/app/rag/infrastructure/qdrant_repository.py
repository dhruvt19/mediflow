"""Qdrant adapter. Vendor SDK types stay inside this module."""

from __future__ import annotations

from typing import Any

from qdrant_client import QdrantClient
from qdrant_client.http.exceptions import UnexpectedResponse
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    FilterSelector,
    MatchAny,
    MatchValue,
    PointStruct,
    VectorParams,
)

from app.core.exceptions import KnowledgeBackendUnavailableError, KnowledgeNotInitializedError
from app.core.logging import get_logger
from app.rag.ids import qdrant_point_id
from app.rag.infrastructure.health import failure_detail
from app.rag.models import BackendHealth, DocumentChunk, RetrievalFilters, RetrievedCandidate

logger = get_logger(__name__)

DISTANCE = Distance.COSINE


def chunk_to_payload(chunk: DocumentChunk) -> dict[str, Any]:
    return {
        "chunk_id": chunk.chunk_id,
        "document_id": chunk.document_id,
        "chunk_index": chunk.chunk_index,
        "text": chunk.text,
        "title": chunk.title,
        "section": chunk.section,
        "document_type": chunk.document_type,
        "category": chunk.category,
        "department": chunk.department,
        "version": chunk.version,
        "effective_date": chunk.effective_date,
        "source": chunk.source,
        "tags": list(chunk.tags),
        "source_reference": chunk.source_reference,
    }


def chunk_from_payload(payload: dict[str, Any]) -> DocumentChunk:
    tags = payload.get("tags") or []
    return DocumentChunk(
        chunk_id=str(payload["chunk_id"]),
        document_id=str(payload["document_id"]),
        chunk_index=int(payload["chunk_index"]),
        text=str(payload["text"]),
        title=str(payload["title"]),
        section=str(payload["section"]),
        document_type=str(payload["document_type"]),
        category=str(payload["category"]),
        department=str(payload["department"]),
        version=str(payload["version"]),
        effective_date=str(payload["effective_date"]),
        source=str(payload["source"]),
        tags=tuple(str(tag) for tag in tags),
        source_reference=str(payload["source_reference"]),
    )


class QdrantRepository:
    def __init__(
        self,
        client: QdrantClient,
        *,
        collection_name: str,
        vector_size: int,
    ) -> None:
        self._client = client
        self._collection_name = collection_name
        self._vector_size = vector_size

    @property
    def collection_name(self) -> str:
        return self._collection_name

    def ensure_ready(self) -> None:
        try:
            if self._client.collection_exists(self._collection_name):
                info = self._client.get_collection(self._collection_name)
                size = _vector_size(info)
                if size is not None and size != self._vector_size:
                    raise KnowledgeNotInitializedError(
                        "The Qdrant collection exists with a different vector size."
                    )
                return
            self._client.create_collection(
                collection_name=self._collection_name,
                vectors_config=VectorParams(size=self._vector_size, distance=DISTANCE),
            )
            logger.info("Created Qdrant collection %s", self._collection_name)
        except KnowledgeNotInitializedError:
            raise
        except Exception as exc:
            raise KnowledgeBackendUnavailableError(
                "Qdrant is unavailable or the collection could not be initialized."
            ) from exc

    def recreate(self) -> None:
        try:
            if self._client.collection_exists(self._collection_name):
                self._client.delete_collection(self._collection_name)
            self._client.create_collection(
                collection_name=self._collection_name,
                vectors_config=VectorParams(size=self._vector_size, distance=DISTANCE),
            )
        except Exception as exc:
            raise KnowledgeBackendUnavailableError(
                "Qdrant is unavailable or the collection could not be recreated."
            ) from exc

    def upsert(self, chunks: list[DocumentChunk], vectors: list[list[float]]) -> int:
        if len(chunks) != len(vectors):
            raise ValueError("chunks and vectors must have the same length")
        if not chunks:
            return 0
        self.ensure_ready()
        points = [
            PointStruct(
                id=qdrant_point_id(chunk.chunk_id),
                vector=vector,
                payload=chunk_to_payload(chunk),
            )
            for chunk, vector in zip(chunks, vectors, strict=True)
        ]
        try:
            self._client.upsert(collection_name=self._collection_name, points=points)
        except Exception as exc:
            raise KnowledgeBackendUnavailableError(
                "Qdrant failed while upserting knowledge chunks."
            ) from exc
        return len(points)

    def delete_document_version(self, document_id: str, version: str) -> int:
        self.ensure_ready()
        try:
            self._client.delete(
                collection_name=self._collection_name,
                points_selector=FilterSelector(
                    filter=Filter(
                        must=[
                            FieldCondition(key="document_id", match=MatchValue(value=document_id)),
                            FieldCondition(key="version", match=MatchValue(value=version)),
                        ]
                    )
                ),
            )
        except Exception as exc:
            raise KnowledgeBackendUnavailableError(
                "Qdrant failed while deleting a document version."
            ) from exc
        return 0

    def search(
        self,
        vector: list[float],
        *,
        top_k: int,
        filters: RetrievalFilters,
    ) -> list[RetrievedCandidate]:
        self.ensure_ready()
        query_filter = _to_qdrant_filter(filters)
        try:
            response = self._client.query_points(
                collection_name=self._collection_name,
                query=vector,
                limit=top_k,
                query_filter=query_filter,
                with_payload=True,
            )
            points = list(response.points)
        except UnexpectedResponse as exc:
            raise KnowledgeBackendUnavailableError("Qdrant rejected the search request.") from exc
        except Exception as exc:
            raise KnowledgeBackendUnavailableError("Qdrant is unavailable.") from exc

        results: list[RetrievedCandidate] = []
        for rank, point in enumerate(points, start=1):
            payload = dict(point.payload or {})
            results.append(
                RetrievedCandidate(
                    chunk=chunk_from_payload(payload),
                    score=float(point.score),
                    rank=rank,
                    backend="qdrant",
                )
            )
        return results

    def count(self) -> int:
        self.ensure_ready()
        try:
            result = self._client.count(collection_name=self._collection_name, exact=True)
            return int(result.count)
        except Exception as exc:
            raise KnowledgeBackendUnavailableError("Qdrant is unavailable.") from exc

    def health(self) -> BackendHealth:
        configured = bool(self._collection_name)
        try:
            self._client.get_collections()
        except Exception as exc:
            return BackendHealth(
                name="qdrant",
                reachable=False,
                configured=configured,
                initialized=False,
                detail=failure_detail(exc),
            )
        try:
            exists = self._client.collection_exists(self._collection_name)
        except Exception as exc:
            return BackendHealth(
                name="qdrant",
                reachable=True,
                configured=configured,
                initialized=False,
                detail=failure_detail(exc),
            )
        return BackendHealth(
            name="qdrant",
            reachable=True,
            configured=configured,
            initialized=bool(exists),
            detail="ok" if exists else "collection_missing",
        )


def _vector_size(info: Any) -> int | None:
    config = getattr(info, "config", None)
    params = getattr(config, "params", None) if config is not None else None
    vectors = getattr(params, "vectors", None) if params is not None else None
    size = getattr(vectors, "size", None)
    return int(size) if size is not None else None


def _to_qdrant_filter(filters: RetrievalFilters) -> Filter | None:
    conditions: list[FieldCondition] = []
    if filters.category:
        conditions.append(FieldCondition(key="category", match=MatchValue(value=filters.category)))
    if filters.document_type:
        conditions.append(
            FieldCondition(key="document_type", match=MatchValue(value=filters.document_type))
        )
    if filters.version:
        conditions.append(FieldCondition(key="version", match=MatchValue(value=filters.version)))
    if filters.department:
        conditions.append(
            FieldCondition(key="department", match=MatchValue(value=filters.department))
        )
    if filters.tags:
        conditions.append(FieldCondition(key="tags", match=MatchAny(any=list(filters.tags))))
    if not conditions:
        return None
    return Filter(must=conditions)
