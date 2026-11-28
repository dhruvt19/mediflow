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
    MatchAny,
    MatchValue,
    PayloadSchemaType,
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
        "content_sha256": chunk.content_sha256,
        "index_generation": chunk.index_generation,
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
        content_sha256=str(payload.get("content_sha256") or ""),
        index_generation=str(payload.get("index_generation") or ""),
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
        #: A read path verified the collection once (AUD-051); reset on any failure.
        self._verified = False

    @property
    def collection_name(self) -> str:
        return self._collection_name

    def ensure_ready(self) -> None:
        """Create the collection if it is missing (``init`` and ingestion only)."""

        try:
            if self._existing_collection_matches():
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

    def verify_ready(self) -> None:
        """Read-only readiness for query paths (AUD-051, AI-21): never creates anything.

        A missing collection, or one with another vector size, raises
        ``KnowledgeNotInitializedError``. The first success is remembered so a
        query costs no extra round trips; a query that later finds the
        collection gone raises the same error and re-arms the check.
        """

        if self._verified:
            return
        try:
            exists = self._existing_collection_matches()
        except KnowledgeNotInitializedError:
            raise
        except Exception as exc:
            raise KnowledgeBackendUnavailableError("Qdrant is unavailable.") from exc
        if not exists:
            raise KnowledgeNotInitializedError("The Qdrant knowledge collection does not exist.")
        self._verified = True

    def _existing_collection_matches(self) -> bool:
        """Whether the collection exists; one with another vector size is an error."""

        if not self._client.collection_exists(self._collection_name):
            return False
        size = _vector_size(self._client.get_collection(self._collection_name))
        if size is not None and size != self._vector_size:
            raise KnowledgeNotInitializedError(
                "The Qdrant collection exists with a different vector size."
            )
        return True

    def _read_failure(self, exc: Exception, message: str) -> Exception:
        """Map a read failure; a missing collection is "not initialized", not an outage."""

        self._verified = False
        if isinstance(exc, UnexpectedResponse) and exc.status_code == 404:
            return KnowledgeNotInitializedError("The Qdrant knowledge collection does not exist.")
        if isinstance(exc, UnexpectedResponse):
            return KnowledgeBackendUnavailableError("Qdrant rejected the request.")
        return KnowledgeBackendUnavailableError(message)

    def recreate(self) -> None:
        self._verified = False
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
                id=qdrant_point_id(chunk.chunk_id, chunk.index_generation),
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
        self.verify_ready()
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
        except Exception as exc:
            raise self._read_failure(exc, "Qdrant is unavailable.") from exc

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

    # -- generations (AUD-021) ------------------------------------------------

    def ensure_generation_mappings(self) -> None:
        """Index ``index_generation`` so generation filters stay fast (ingestion only)."""

        self.ensure_ready()
        try:
            self._client.create_payload_index(
                collection_name=self._collection_name,
                field_name="index_generation",
                field_schema=PayloadSchemaType.KEYWORD,
            )
        # An existing index is not an error.
        except Exception as exc:  # pylint: disable=broad-exception-caught
            logger.info("Qdrant generation payload index not created: %s", type(exc).__name__)

    def count_generation(self, generation: str) -> int:
        """Exact number of points stored for one ingestion generation."""

        self.verify_ready()
        try:
            return int(
                self._client.count(
                    collection_name=self._collection_name,
                    count_filter=_generation_filter(generation),
                    exact=True,
                ).count
            )
        except Exception as exc:
            raise self._read_failure(exc, "Qdrant failed while counting.") from exc

    def generation_hashes(self, generation: str) -> dict[str, str]:
        """``chunk_id -> content_sha256`` for one generation (for change detection)."""

        self.verify_ready()
        hashes: dict[str, str] = {}
        offset = None
        try:
            while True:
                points, offset = self._client.scroll(
                    collection_name=self._collection_name,
                    scroll_filter=_generation_filter(generation),
                    limit=256,
                    offset=offset,
                    with_payload=["chunk_id", "content_sha256"],
                    with_vectors=False,
                )
                for point in points:
                    payload = dict(point.payload or {})
                    hashes[str(payload.get("chunk_id"))] = str(payload.get("content_sha256") or "")
                if offset is None:
                    return hashes
        except Exception as exc:
            raise self._read_failure(exc, "Qdrant failed while reading hashes.") from exc

    def delete_generation(self, generation: str) -> None:
        """Remove every point of one generation (a failed or retired build)."""

        self._delete(_generation_filter(generation))

    def delete_all_except_generation(self, generation: str) -> None:
        """Remove everything not in ``generation`` - retired and pre-generation points."""

        self._delete(
            Filter(
                must_not=[
                    FieldCondition(key="index_generation", match=MatchValue(value=generation))
                ]
            )
        )

    def _delete(self, selector_filter: Filter) -> None:
        self.ensure_ready()
        try:
            self._client.delete(
                collection_name=self._collection_name,
                points_selector=FilterSelector(filter=selector_filter),
                wait=True,
            )
        except Exception as exc:
            raise KnowledgeBackendUnavailableError("Qdrant failed while deleting points.") from exc

    def count(self) -> int:
        self.verify_ready()
        try:
            result = self._client.count(collection_name=self._collection_name, exact=True)
            return int(result.count)
        except Exception as exc:
            raise self._read_failure(exc, "Qdrant is unavailable.") from exc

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
    conditions: list[Condition] = []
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
    if filters.index_generation:
        conditions.append(
            FieldCondition(key="index_generation", match=MatchValue(value=filters.index_generation))
        )
    if not conditions:
        return None
    return Filter(must=conditions)


def _generation_filter(generation: str) -> Filter:
    return Filter(must=[FieldCondition(key="index_generation", match=MatchValue(value=generation))])
