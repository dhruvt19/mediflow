"""AUD-051 (AI-21, AI-20): query paths never create indexes; ``section.text`` matching.

Mocked vendor clients only: the assertions are about which calls the
repositories make, so no Qdrant or Elasticsearch is needed.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
from elastic_transport import ApiResponseMeta, HttpHeaders, NodeConfig
from elasticsearch import NotFoundError
from qdrant_client.http.exceptions import UnexpectedResponse

from app.core.exceptions import KnowledgeBackendUnavailableError, KnowledgeNotInitializedError
from app.rag.infrastructure.elasticsearch_repository import (
    INDEX_MAPPINGS,
    SEARCH_FIELDS,
    ElasticsearchRepository,
)
from app.rag.infrastructure.qdrant_repository import QdrantRepository
from app.rag.models import RetrievalFilters

VECTOR = [0.1] * 4


def _collection(size: int) -> SimpleNamespace:
    return SimpleNamespace(
        config=SimpleNamespace(params=SimpleNamespace(vectors=SimpleNamespace(size=size)))
    )


def _qdrant(*, exists: bool, size: int = 4) -> tuple[QdrantRepository, Mock]:
    client = Mock()
    client.collection_exists.return_value = exists
    client.get_collection.return_value = _collection(size)
    client.query_points.return_value = SimpleNamespace(points=[])
    client.count.return_value = SimpleNamespace(count=0)
    return QdrantRepository(client, collection_name="knowledge", vector_size=4), client


def _qdrant_missing_collection() -> UnexpectedResponse:
    return UnexpectedResponse(404, "Not Found", b"{}", httpx.Headers())


# --- Qdrant -------------------------------------------------------------------


def test_qdrant_search_on_a_missing_collection_is_not_initialized_and_creates_nothing() -> None:
    repository, client = _qdrant(exists=False)

    with pytest.raises(KnowledgeNotInitializedError):
        repository.search(VECTOR, top_k=5, filters=RetrievalFilters())

    client.create_collection.assert_not_called()
    client.query_points.assert_not_called()


@pytest.mark.parametrize(
    ("read", "args"), [("count", ()), ("count_generation", ("g1",)), ("generation_hashes", ("g1",))]
)
def test_qdrant_reads_never_create_the_collection(read: str, args: tuple[str, ...]) -> None:
    repository, client = _qdrant(exists=False)

    with pytest.raises(KnowledgeNotInitializedError):
        getattr(repository, read)(*args)
    assert repository.health().initialized is False

    client.create_collection.assert_not_called()
    client.create_payload_index.assert_not_called()


def test_qdrant_search_verifies_once_then_queries_directly() -> None:
    repository, client = _qdrant(exists=True)

    for _ in range(3):
        repository.search(VECTOR, top_k=5, filters=RetrievalFilters())

    assert client.collection_exists.call_count == 1
    assert client.query_points.call_count == 3
    client.create_collection.assert_not_called()


def test_a_collection_deleted_after_verification_is_reported_and_rechecked() -> None:
    repository, client = _qdrant(exists=True)
    repository.search(VECTOR, top_k=5, filters=RetrievalFilters())
    client.query_points.side_effect = _qdrant_missing_collection()

    with pytest.raises(KnowledgeNotInitializedError):
        repository.search(VECTOR, top_k=5, filters=RetrievalFilters())

    client.collection_exists.return_value = False
    client.query_points.side_effect = None
    with pytest.raises(KnowledgeNotInitializedError):
        repository.search(VECTOR, top_k=5, filters=RetrievalFilters())
    assert client.collection_exists.call_count == 2  # the check was re-armed
    client.create_collection.assert_not_called()


def test_a_collection_with_another_vector_size_is_refused_on_read() -> None:
    repository, client = _qdrant(exists=True, size=768)

    with pytest.raises(KnowledgeNotInitializedError, match="vector size"):
        repository.search(VECTOR, top_k=5, filters=RetrievalFilters())
    client.query_points.assert_not_called()


def test_an_unreachable_qdrant_is_unavailable_not_uninitialized() -> None:
    repository, client = _qdrant(exists=True)
    client.collection_exists.side_effect = ConnectionError("refused")

    with pytest.raises(KnowledgeBackendUnavailableError):
        repository.search(VECTOR, top_k=5, filters=RetrievalFilters())


def test_init_and_ingestion_still_create_the_collection() -> None:
    repository, client = _qdrant(exists=False)

    repository.ensure_ready()

    client.create_collection.assert_called_once()


# --- Elasticsearch --------------------------------------------------------------


def _index_missing() -> NotFoundError:
    meta = ApiResponseMeta(
        status=404,
        http_version="1.1",
        headers=HttpHeaders(),
        duration=0.0,
        node=NodeConfig("http", "localhost", 9200),
    )
    return NotFoundError("index_not_found_exception", meta, {})


def _elasticsearch() -> tuple[ElasticsearchRepository, Mock]:
    client = Mock()
    client.search.return_value = {"hits": {"hits": []}}
    client.count.return_value = {"count": 0}
    client.ping.return_value = True
    client.indices.exists.return_value = False
    return ElasticsearchRepository(client, index_name="knowledge"), client


def test_es_search_on_a_missing_index_is_not_initialized_and_creates_nothing() -> None:
    repository, client = _elasticsearch()
    client.search.side_effect = _index_missing()

    with pytest.raises(KnowledgeNotInitializedError):
        repository.search("contact isolation", top_k=5, filters=RetrievalFilters())

    client.indices.create.assert_not_called()
    client.indices.exists.assert_not_called()  # no pre-check round trip on queries


@pytest.mark.parametrize(("read", "args"), [("count", ()), ("count_generation", ("g1",))])
def test_es_counts_on_a_missing_index_are_not_initialized(read: str, args: tuple[str, ...]) -> None:
    repository, client = _elasticsearch()
    client.count.side_effect = _index_missing()

    with pytest.raises(KnowledgeNotInitializedError):
        getattr(repository, read)(*args)
    client.indices.create.assert_not_called()


def test_es_health_reports_a_missing_index_without_creating_it() -> None:
    repository, client = _elasticsearch()

    health = repository.health()

    assert health.reachable and not health.initialized
    assert health.detail == "index_missing"
    client.indices.create.assert_not_called()


def test_es_init_still_creates_the_index_with_the_section_text_field() -> None:
    repository, client = _elasticsearch()

    repository.ensure_ready()

    mappings = client.indices.create.call_args.kwargs["mappings"]
    assert mappings["properties"]["section"] == {
        "type": "keyword",
        "fields": {"text": {"type": "text", "analyzer": "english"}},
    }


# --- section.text (AI-20) -------------------------------------------------------


def test_queries_match_the_analysed_section_field_and_filters_stay_keyword() -> None:
    repository, client = _elasticsearch()

    repository.search(
        "pressure injury documentation",
        top_k=5,
        filters=RetrievalFilters(category="nursing", index_generation="g1"),
    )

    query = client.search.call_args.kwargs["query"]["bool"]
    assert query["must"][0]["multi_match"]["fields"] == ["text^2", "title", "section.text"]
    assert {"term": {"category": "nursing"}} in query["filter"]
    assert {"term": {"index_generation": "g1"}} in query["filter"]
    assert "section.text" in SEARCH_FIELDS
    assert INDEX_MAPPINGS["properties"]["section"]["type"] == "keyword"


def test_an_existing_index_gets_the_section_multi_field_in_place() -> None:
    repository, client = _elasticsearch()
    client.indices.exists.return_value = True

    repository.ensure_generation_mappings()

    properties = client.indices.put_mapping.call_args.kwargs["properties"]
    assert properties["section"]["fields"]["text"]["type"] == "text"
    assert properties["index_generation"] == {"type": "keyword"}
    client.indices.create.assert_not_called()
