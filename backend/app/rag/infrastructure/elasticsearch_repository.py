"""Elasticsearch BM25 adapter. Vendor SDK types stay inside this module."""

from __future__ import annotations

from typing import Any

from elasticsearch import Elasticsearch, NotFoundError
from elasticsearch.exceptions import ApiError, TransportError
from elasticsearch.exceptions import ConnectionError as ESConnectionError

from app.core.exceptions import KnowledgeBackendUnavailableError
from app.core.logging import get_logger
from app.rag.infrastructure.health import failure_detail
from app.rag.models import BackendHealth, DocumentChunk, RetrievalFilters, RetrievedCandidate

logger = get_logger(__name__)

INDEX_MAPPINGS: dict[str, Any] = {
    "properties": {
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


def chunk_to_document(chunk: DocumentChunk) -> dict[str, Any]:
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

    def upsert(self, chunks: list[DocumentChunk]) -> int:
        if not chunks:
            return 0
        self.ensure_ready()
        operations: list[dict[str, Any]] = []
        for chunk in chunks:
            operations.append({"index": {"_index": self._index_name, "_id": chunk.chunk_id}})
            operations.append(chunk_to_document(chunk))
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

    def delete_document_version(self, document_id: str, version: str) -> int:
        self.ensure_ready()
        try:
            response = self._client.delete_by_query(
                index=self._index_name,
                query={
                    "bool": {
                        "filter": [
                            {"term": {"document_id": document_id}},
                            {"term": {"version": version}},
                        ]
                    }
                },
                refresh=True,
            )
            return int(response.get("deleted", 0))
        except Exception as exc:
            raise KnowledgeBackendUnavailableError(
                "Elasticsearch failed while deleting a document version."
            ) from exc

    def search(
        self,
        query: str,
        *,
        top_k: int,
        filters: RetrievalFilters,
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
        filter_clauses = _to_es_filters(filters)
        if filter_clauses:
            body_query["bool"]["filter"] = filter_clauses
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
