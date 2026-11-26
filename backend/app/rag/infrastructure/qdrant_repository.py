"""Qdrant adapter. Vendor SDK types stay inside this module."""

from __future__ import annotations

from typing import Any

from qdrant_client import QdrantClient
from qdrant_client.http.exceptions import UnexpectedResponse
from qdrant_client.models import (
    Condition,
    Distance,
    FieldCondition,
    Filter,
    FilterSelector,
    IsEmptyCondition,
    MatchAny,
    MatchValue,
    PayloadField,
    PayloadSchemaType,
    PointStruct,
    VectorParams,
)

from app.core.exceptions import KnowledgeBackendUnavailableError, KnowledgeNotInitializedError
from app.core.logging import get_logger
from app.rag.fingerprints import chunk_content_sha256
from app.rag.ids import generation_point_id
from app.rag.infrastructure.health import failure_detail
from app.rag.models import BackendHealth, DocumentChunk, RetrievalFilters, RetrievedCandidate

logger = get_logger(__name__)

DISTANCE = Distance.COSINE
GENERATION_FIELD = "generation_id"
MANIFEST_PAGE_SIZE = 256


def chunk_to_payload(chunk: DocumentChunk, *, generation_id: str) -> dict[str, Any]:
    return {
        GENERATION_FIELD: generation_id,
        "content_sha256": chunk_content_sha256(chunk),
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

    def ensure_generation_schema(self) -> None:
        """Index ``generation_id`` for filtered search; needs write credentials."""
        self.ensure_ready()
        try:
            self._client.create_payload_index(
                collection_name=self._collection_name,
                field_name=GENERATION_FIELD,
                field_schema=PayloadSchemaType.KEYWORD,
            )
        except Exception as exc:
            raise KnowledgeBackendUnavailableError(
                "Qdrant could not prepare the knowledge generation payload index."
            ) from exc

    def upsert(
        self, chunks: list[DocumentChunk], vectors: list[list[float]], *, generation_id: str
    ) -> int:
        if len(chunks) != len(vectors):
            raise ValueError("chunks and vectors must have the same length")
        if not chunks:
            return 0
        self.ensure_ready()
        points = [
            PointStruct(
                id=generation_point_id(generation_id, chunk.chunk_id),
                vector=vector,
                payload=chunk_to_payload(chunk, generation_id=generation_id),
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

    def generation_manifest(self, generation_id: str) -> dict[str, str]:
        self.ensure_ready()
        manifest: dict[str, str] = {}
        offset = None
        try:
            while True:
                points, offset = self._client.scroll(
                    collection_name=self._collection_name,
                    scroll_filter=_generation_filter(generation_id),
                    limit=MANIFEST_PAGE_SIZE,
                    offset=offset,
                    with_payload=["chunk_id", "content_sha256"],
                    with_vectors=False,
                )
                for point in points:
                    payload = dict(point.payload or {})
                    manifest[str(payload.get("chunk_id"))] = str(payload.get("content_sha256"))
                if offset is None:
                    return manifest
        except Exception as exc:
            raise KnowledgeBackendUnavailableError(
                "Qdrant failed while reading back a knowledge generation."
            ) from exc

    def delete_generation(self, generation_id: str) -> None:
        self._delete_where(_generation_filter(generation_id))

    def delete_unversioned(self) -> None:
        self._delete_where(
            Filter(must=[IsEmptyCondition(is_empty=PayloadField(key=GENERATION_FIELD))])
        )

    def _delete_where(self, selector: Filter) -> None:
        self.ensure_ready()
        try:
            self._client.delete(
                collection_name=self._collection_name,
                points_selector=FilterSelector(filter=selector),
                wait=True,
            )
        except Exception as exc:
            raise KnowledgeBackendUnavailableError(
                "Qdrant failed while deleting knowledge records."
            ) from exc

    def search(
        self,
        vector: list[float],
        *,
        top_k: int,
        filters: RetrievalFilters,
        generation_id: str,
    ) -> list[RetrievedCandidate]:
        self.ensure_ready()
        query_filter = _to_qdrant_filter(filters, generation_id=generation_id)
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


def _generation_filter(generation_id: str) -> Filter:
    return Filter(
        must=[FieldCondition(key=GENERATION_FIELD, match=MatchValue(value=generation_id))]
    )


def _to_qdrant_filter(filters: RetrievalFilters, *, generation_id: str) -> Filter:
    # The generation condition is unconditional: a search never crosses snapshots.
    conditions: list[Condition] = [
        FieldCondition(key=GENERATION_FIELD, match=MatchValue(value=generation_id))
    ]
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
    return Filter(must=conditions)
