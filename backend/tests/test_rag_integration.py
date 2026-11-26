"""Integration tests against disposable Qdrant/Elasticsearch indexes.

These tests never touch the development collection/index names. They skip
when local backends are not running.
"""

from __future__ import annotations

import os
import re
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import jwt
import pytest

from app.core.exceptions import KnowledgeBackendUnavailableError
from app.rag.embeddings import HashEmbeddingService
from app.rag.generations import InMemoryGenerationRegistry, StagingRequest
from app.rag.hybrid import HybridRetriever
from app.rag.ingestion import IngestionService
from app.rag.models import RetrievalFilters, SourceDocument
from app.rag.retrievers import LexicalRetriever, SemanticRetriever

QDRANT_URL = os.environ.get("QDRANT_URL", "http://localhost:6333")
ES_URL = os.environ.get("ELASTICSEARCH_URL", "http://localhost:9200")


def qdrant_client(*, timeout: float, collection: str | None = None):
    """Use operator-issued query credentials or an exact temporary test grant."""
    from qdrant_client import QdrantClient

    key = os.environ.get("QDRANT_API_KEY", "")
    signing_key = os.environ.get("QDRANT_TEST_SIGNING_KEY", "")
    if collection is not None and signing_key:
        if not re.fullmatch(r"mediflow_test_[a-f0-9]{32}", collection):
            raise ValueError("Refusing a test credential for a non-disposable collection")
        key = jwt.encode(
            {
                "exp": int(time.time()) + 3600,
                "access": [{"collection": collection, "access": "rw"}],
            },
            signing_key,
            algorithm="HS256",
        )
    return QdrantClient(
        url=QDRANT_URL, api_key=key or None, timeout=timeout, check_compatibility=False
    )


def vector_test_operator(collection: str):
    """Provision a fresh disposable collection with the separate operator key."""
    signing_key = os.environ.get("QDRANT_TEST_SIGNING_KEY", "")
    if not signing_key:
        return None
    if not re.fullmatch(r"mediflow_test_[a-f0-9]{32}", collection):
        raise ValueError("Refusing operator provisioning outside disposable collections")
    from qdrant_client import QdrantClient
    from qdrant_client.models import Distance, VectorParams

    operator = QdrantClient(
        url=QDRANT_URL, api_key=signing_key, timeout=10, check_compatibility=False
    )
    if operator.collection_exists(collection):
        operator.close()
        raise ValueError("Refusing to reuse a pre-existing disposable collection")
    operator.create_collection(
        collection, vectors_config=VectorParams(size=384, distance=Distance.COSINE)
    )
    return operator


def elasticsearch_client(*, timeout: float):
    from elasticsearch import Elasticsearch

    username = os.environ.get("ELASTICSEARCH_USERNAME", "")
    password = os.environ.get("ELASTICSEARCH_PASSWORD", "")
    auth = (username, password) if username and password else None
    return Elasticsearch(ES_URL, basic_auth=auth, request_timeout=timeout)


def _backends_available() -> bool:
    try:
        qdrant = qdrant_client(timeout=2)
        collections = qdrant.get_collections()
        qdrant.close()
        _ = collections
    except Exception:
        return False
    try:
        es = elasticsearch_client(timeout=2)
        ok = bool(es.ping())
        es.close()
        return ok
    except Exception:
        return False


pytestmark = pytest.mark.skipif(
    not _backends_available(),
    reason="Qdrant and Elasticsearch are not available for RAG integration tests",
)


def _test_document() -> SourceDocument:
    return SourceDocument(
        document_id="contact-isolation-sop",
        title="Contact Isolation SOP",
        source="synthetic-hospital-knowledge",
        document_type="sop",
        version="1.0",
        effective_date="2026-03-01",
        category="infection-control",
        department="infection-control",
        tags=("isolation", "ppe"),
        text=(
            "## PPE\n\n"
            "Gown and gloves before entering a C. difficile contact isolation room. "
            "Wash with soap and water after removing PPE.\n\n"
            "## Cleaning\n\n"
            "Request sporicidal cleaning. This is not airborne isolation.\n"
        ),
        relative_path="contact.md",
    )


@pytest.fixture
def isolated_indexes():
    from app.rag.infrastructure.elasticsearch_repository import ElasticsearchRepository
    from app.rag.infrastructure.qdrant_repository import QdrantRepository

    suffix = uuid.uuid4().hex
    collection = f"mediflow_test_{suffix}"
    index = f"mediflow_test_{suffix}"
    vector_client = qdrant_client(timeout=10, collection=collection)
    es_client = elasticsearch_client(timeout=10)
    qdrant = QdrantRepository(vector_client, collection_name=collection, vector_size=384)
    elasticsearch = ElasticsearchRepository(es_client, index_name=index)
    operator = vector_test_operator(collection)
    try:
        qdrant.ensure_ready()
        elasticsearch.ensure_ready()
        yield qdrant, elasticsearch, vector_client, es_client
    finally:
        try:
            if vector_client.collection_exists(collection):
                (operator or vector_client).delete_collection(collection)
        except Exception:
            pass
        try:
            if es_client.indices.exists(index=index):
                es_client.indices.delete(index=index)
        except Exception:
            pass
        vector_client.close()
        es_client.close()
        if operator is not None:
            operator.close()


def _registry_with_active_generation() -> InMemoryGenerationRegistry:
    """A published (empty) generation, so a request reaches the backends."""
    registry = InMemoryGenerationRegistry()
    staged = registry.create_staging(
        StagingRequest(
            base_generation_id=None,
            corpus_version="test",
            embedding_model="hash-embedding-test",
            embedding_dimension=384,
            document_count=0,
            chunk_count=0,
            manifest_sha256="0" * 64,
        )
    )
    registry.mark_validated(staged.id)
    registry.publish(staged.id, expected_active_id=None)
    return registry


def test_real_ingest_idempotent_and_retrieve(isolated_indexes) -> None:
    qdrant, elasticsearch, _, _ = isolated_indexes
    embeddings = HashEmbeddingService()
    generations = InMemoryGenerationRegistry()
    ingestion = IngestionService(qdrant, elasticsearch, embeddings, generations=generations)
    document = _test_document()
    first = ingestion.ingest_documents([document])
    second = ingestion.ingest_documents([document])
    assert first.success and second.success
    assert (first.outcome, second.outcome) == ("published", "unchanged")
    assert qdrant.count() == first.chunk_count == second.chunk_count
    assert elasticsearch.count() == first.chunk_count

    retriever = HybridRetriever(
        SemanticRetriever(qdrant, embeddings),
        LexicalRetriever(elasticsearch),
        generations=generations,
        embedding_model=embeddings.model_name,
        embedding_dimension=384,
        rrf_k=60,
        query_max_length=500,
    )
    lexical = retriever.retrieve("C. difficile sporicidal", top_k=5, strategy="lexical")
    semantic = retriever.retrieve("C. difficile sporicidal", top_k=5, strategy="semantic")
    hybrid = retriever.retrieve("C. difficile sporicidal", top_k=5, strategy="hybrid")
    assert lexical.retrieval_metadata.evidence_found
    assert semantic.retrieval_metadata.evidence_found
    assert hybrid.retrieval_metadata.evidence_found
    assert hybrid.results[0].document_id == "contact-isolation-sop"
    assert hybrid.results[0].version == "1.0"
    assert [item.final_rank for item in hybrid.results] == list(range(1, len(hybrid.results) + 1))

    filtered = retriever.retrieve(
        "C. difficile",
        top_k=5,
        filters=RetrievalFilters(category="missing-category"),
    )
    assert filtered.results == ()
    assert filtered.retrieval_metadata.evidence_found is False

    v2 = replace(
        document,
        version="2.0",
        text=document.text + "\n\nVersion two note.\n",
    )
    third = ingestion.ingest_documents([v2])
    assert third.success and third.outcome == "published"
    hits = retriever.retrieve("Version two note", top_k=5, strategy="lexical")
    assert hits.results and all(item.version == "2.0" for item in hits.results)
    # The superseded version is no longer visible in either backend.
    for strategy in ("lexical", "semantic"):
        result = retriever.retrieve("C. difficile sporicidal", top_k=5, strategy=strategy)
        assert all(item.version == "2.0" for item in result.results)


def test_concurrent_retrieval_is_isolated(isolated_indexes) -> None:
    qdrant, elasticsearch, _, _ = isolated_indexes
    embeddings = HashEmbeddingService()
    generations = InMemoryGenerationRegistry()
    IngestionService(qdrant, elasticsearch, embeddings, generations=generations).ingest_documents(
        [_test_document()]
    )
    retriever = HybridRetriever(
        SemanticRetriever(qdrant, embeddings),
        LexicalRetriever(elasticsearch),
        generations=generations,
        embedding_model=embeddings.model_name,
        embedding_dimension=384,
        rrf_k=60,
        query_max_length=500,
    )

    def _run() -> str:
        result = retriever.retrieve("contact isolation gloves", top_k=3)
        return result.results[0].chunk_id if result.results else ""

    with ThreadPoolExecutor(max_workers=8) as pool:
        ids = list(pool.map(lambda _: _run(), range(8)))
    assert len(set(ids)) == 1
    assert ids[0]


def test_unavailable_elasticsearch_fails_loudly(isolated_indexes) -> None:
    qdrant, _, _, _ = isolated_indexes
    from elasticsearch import Elasticsearch

    from app.rag.infrastructure.elasticsearch_repository import ElasticsearchRepository

    dead = ElasticsearchRepository(
        Elasticsearch("http://127.0.0.1:59999", request_timeout=1),
        index_name="mediflow_test_dead",
    )
    embeddings = HashEmbeddingService()
    retriever = HybridRetriever(
        SemanticRetriever(qdrant, embeddings),
        LexicalRetriever(dead),
        generations=_registry_with_active_generation(),
        embedding_model=embeddings.model_name,
        embedding_dimension=384,
        rrf_k=60,
        query_max_length=500,
    )
    with pytest.raises(KnowledgeBackendUnavailableError):
        retriever.retrieve("contact isolation", top_k=3, strategy="hybrid")
