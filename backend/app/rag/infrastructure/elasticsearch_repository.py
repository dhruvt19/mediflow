"""Elasticsearch BM25 adapter. Vendor SDK types stay inside this module."""

from __future__ import annotations

from typing import Any

from elasticsearch import Elasticsearch, NotFoundError
from elasticsearch.exceptions import ApiError, TransportError
from elasticsearch.exceptions import ConnectionError as ESConnectionError

from app.core.exceptions import KnowledgeBackendUnavailableError
from app.core.logging import get_logger
from app.rag.fingerprints import chunk_content_sha256
from app.rag.ids import generation_document_id
from app.rag.infrastructure.health import failure_detail
from app.rag.models import BackendHealth, DocumentChunk, RetrievalFilters, RetrievedCandidate

logger = get_logger(__name__)

GENERATION_FIELD = "generation_id"
MANIFEST_PAGE_SIZE = 500

#: Stage 3 fields. Added to an existing index with ``put_mapping`` *before* any
#: record carries them, so dynamic mapping can never type them as analyzed text.
GENERATION_MAPPINGS: dict[str, Any] = {
    GENERATION_FIELD: {"type": "keyword"},
    "content_sha256": {"type": "keyword"},
}

INDEX_MAPPINGS: dict[str, Any] = {
    "properties": {
        **GENERATION_MAPPINGS,
        "chunk_id": {"type": "keyword"},
        "document_id": {"type": "keyword"},
        "chunk_index": {"type": "integer"},
        "text": {"type": "text", "analyzer": "english"},
        "title": {"type": "text", "analyzer": "english"},
        "section": {"type": "keyword"},
        "document_type": {"type": "keyword"},
        "category": {"type": "keyword"},
        "department": {"type": "keyword"},
        "version": {"type": "keyword"},
        "effective_date": {"type": "date", "format": "yyyy-MM-dd||strict_date_optional_time"},
        "source": {"type": "keyword"},
        "tags": {"type": "keyword"},
        "source_reference": {"type": "keyword"},
    }
}


def chunk_to_document(chunk: DocumentChunk, *, generation_id: str) -> dict[str, Any]:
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


def chunk_from_document(source: dict[str, Any]) -> DocumentChunk:
    tags = source.get("tags") or []
    return DocumentChunk(
        chunk_id=str(source["chunk_id"]),
        document_id=str(source["document_id"]),
        chunk_index=int(source["chunk_index"]),
        text=str(source["text"]),
        title=str(source["title"]),
        section=str(source["section"]),
        document_type=str(source["document_type"]),
        category=str(source["category"]),
        department=str(source["department"]),
        version=str(source["version"]),
        effective_date=str(source["effective_date"]),
        source=str(source["source"]),
        tags=tuple(str(tag) for tag in tags),
        source_reference=str(source["source_reference"]),
    )


class ElasticsearchRepository:
    def __init__(self, client: Elasticsearch, *, index_name: str) -> None:
        self._client = client
        self._index_name = index_name

    @property
    def index_name(self) -> str:
        return self._index_name

    def ensure_ready(self) -> None:
        try:
            if self._client.indices.exists(index=self._index_name):
                return
            self._client.indices.create(index=self._index_name, mappings=INDEX_MAPPINGS)
            logger.info("Created Elasticsearch index %s", self._index_name)
        except Exception as exc:
            raise KnowledgeBackendUnavailableError(
                "Elasticsearch is unavailable or the index could not be initialized."
            ) from exc

    def recreate(self) -> None:
        try:
            if self._client.indices.exists(index=self._index_name):
                self._client.indices.delete(index=self._index_name)
            self._client.indices.create(index=self._index_name, mappings=INDEX_MAPPINGS)
        except Exception as exc:
            raise KnowledgeBackendUnavailableError(
                "Elasticsearch is unavailable or the index could not be recreated."
            ) from exc

    def ensure_generation_schema(self) -> None:
        """Map the generation fields as keywords; needs write/manage credentials."""
        self.ensure_ready()
        try:
            self._client.indices.put_mapping(index=self._index_name, properties=GENERATION_MAPPINGS)
        except Exception as exc:
            raise KnowledgeBackendUnavailableError(
                "Elasticsearch could not prepare the knowledge generation mapping."
            ) from exc

    def upsert(self, chunks: list[DocumentChunk], *, generation_id: str) -> int:
        if not chunks:
            return 0
        self.ensure_ready()
        operations: list[dict[str, Any]] = []
        for chunk in chunks:
            operations.append(
                {
                    "index": {
                        "_index": self._index_name,
                        "_id": generation_document_id(generation_id, chunk.chunk_id),
                    }
                }
            )
            operations.append(chunk_to_document(chunk, generation_id=generation_id))
        try:
            response = self._client.bulk(operations=operations, refresh="wait_for")
        except Exception as exc:
            raise KnowledgeBackendUnavailableError(
                "Elasticsearch failed while upserting knowledge chunks."
            ) from exc
        if response.get("errors"):
            raise KnowledgeBackendUnavailableError(
                "Elasticsearch rejected one or more knowledge chunks."
            )
        return len(chunks)

    def generation_manifest(self, generation_id: str) -> dict[str, str]:
        self.ensure_ready()
        manifest: dict[str, str] = {}
        search_after: list[Any] | None = None
        try:
            while True:
                response = self._client.search(
                    index=self._index_name,
                    query={"bool": {"filter": [{"term": {GENERATION_FIELD: generation_id}}]}},
                    source_includes=["chunk_id", "content_sha256"],
                    sort=[{"chunk_id": "asc"}],
                    size=MANIFEST_PAGE_SIZE,
                    search_after=search_after,
                )
                hits = response.get("hits", {}).get("hits", [])
                for hit in hits:
                    source = dict(hit.get("_source") or {})
                    manifest[str(source.get("chunk_id"))] = str(source.get("content_sha256"))
                if len(hits) < MANIFEST_PAGE_SIZE:
                    return manifest
                search_after = hits[-1]["sort"]
        except Exception as exc:
            raise KnowledgeBackendUnavailableError(
                "Elasticsearch failed while reading back a knowledge generation."
            ) from exc

    def delete_generation(self, generation_id: str) -> None:
        self._delete_where({"bool": {"filter": [{"term": {GENERATION_FIELD: generation_id}}]}})

    def delete_unversioned(self) -> None:
        self._delete_where({"bool": {"must_not": [{"exists": {"field": GENERATION_FIELD}}]}})

    def _delete_where(self, query: dict[str, Any]) -> None:
        self.ensure_ready()
        try:
            self._client.delete_by_query(
                index=self._index_name, query=query, refresh=True, conflicts="proceed"
            )
        except Exception as exc:
            raise KnowledgeBackendUnavailableError(
                "Elasticsearch failed while deleting knowledge records."
            ) from exc

    def search(
        self,
        query: str,
        *,
        top_k: int,
        filters: RetrievalFilters,
        generation_id: str,
    ) -> list[RetrievedCandidate]:
        self.ensure_ready()
        body_query: dict[str, Any] = {
            "bool": {
                "must": [
                    {
                        "multi_match": {
                            "query": query,
                            "fields": ["text^2", "title", "section"],
                            "type": "best_fields",
                        }
                    }
                ]
            }
        }
        # The generation clause is unconditional: a search never crosses snapshots.
        body_query["bool"]["filter"] = [
            {"term": {GENERATION_FIELD: generation_id}},
            *_to_es_filters(filters),
        ]
        try:
            response = self._client.search(
                index=self._index_name,
                query=body_query,
                size=top_k,
            )
        except NotFoundError as exc:
            raise KnowledgeBackendUnavailableError(
                "The Elasticsearch knowledge index does not exist."
            ) from exc
        except (ESConnectionError, TransportError, ApiError) as exc:
            raise KnowledgeBackendUnavailableError("Elasticsearch is unavailable.") from exc
        except Exception as exc:
            raise KnowledgeBackendUnavailableError("Elasticsearch is unavailable.") from exc

        hits = response.get("hits", {}).get("hits", [])
        results: list[RetrievedCandidate] = []
        for rank, hit in enumerate(hits, start=1):
            source = dict(hit.get("_source") or {})
            results.append(
                RetrievedCandidate(
                    chunk=chunk_from_document(source),
                    score=float(hit.get("_score") or 0.0),
                    rank=rank,
                    backend="elasticsearch",
                )
            )
        return results

    def count(self) -> int:
        self.ensure_ready()
        try:
            response = self._client.count(index=self._index_name)
            return int(response.get("count", 0))
        except Exception as exc:
            raise KnowledgeBackendUnavailableError("Elasticsearch is unavailable.") from exc

    def health(self) -> BackendHealth:
        configured = bool(self._index_name)
        detail = "unreachable"
        try:
            reachable = bool(self._client.ping())
        except Exception:
            reachable = False
        if not reachable:
            try:
                # ping() deliberately collapses 401/403 into False in the SDK.
                self._client.info()
                reachable = True
            except Exception as exc:
                detail = failure_detail(exc)
        if not reachable:
            return BackendHealth(
                name="elasticsearch",
                reachable=False,
                configured=configured,
                initialized=False,
                detail=detail,
            )
        try:
            exists = bool(self._client.indices.exists(index=self._index_name))
        except Exception as exc:
            return BackendHealth(
                name="elasticsearch",
                reachable=True,
                configured=configured,
                initialized=False,
                detail=failure_detail(exc),
            )
        return BackendHealth(
            name="elasticsearch",
            reachable=True,
            configured=configured,
            initialized=exists,
            detail="ok" if exists else "index_missing",
        )


def _to_es_filters(filters: RetrievalFilters) -> list[dict[str, Any]]:
    clauses: list[dict[str, Any]] = []
    if filters.category:
        clauses.append({"term": {"category": filters.category}})
    if filters.document_type:
        clauses.append({"term": {"document_type": filters.document_type}})
    if filters.version:
        clauses.append({"term": {"version": filters.version}})
    if filters.department:
        clauses.append({"term": {"department": filters.department}})
    if filters.tags:
        clauses.append({"terms": {"tags": list(filters.tags)}})
    return clauses
