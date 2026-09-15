"""Integration tests against disposable Qdrant/Elasticsearch indexes.

These tests never touch the development collection/index names. They skip
when local backends are not running.
"""

from __future__ import annotations

import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest

from app.core.exceptions import KnowledgeBackendUnavailableError
from app.rag.embeddings import HashEmbeddingService
from app.rag.hybrid import HybridRetriever
from app.rag.ingestion import IngestionService
from app.rag.models import RetrievalFilters, SourceDocument
from app.rag.retrievers import LexicalRetriever, SemanticRetriever

QDRANT_URL = os.environ.get("QDRANT_URL", "http://localhost:6333")
ES_URL = os.environ.get("ELASTICSEARCH_URL", "http://localhost:9200")


def _backends_available() -> bool:
    try:
        from elasticsearch import Elasticsearch
        from qdrant_client import QdrantClient
    except ImportError:
        return False
    try:
        qdrant = QdrantClient(url=QDRANT_URL, timeout=2, check_compatibility=False)
        collections = qdrant.get_collections()
        qdrant.close()
        _ = collections
    except Exception:
        return False
    try:
        es = Elasticsearch(ES_URL, request_timeout=2)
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
    from elasticsearch import Elasticsearch
    from qdrant_client import QdrantClient

    from app.rag.infrastructure.elasticsearch_repository import ElasticsearchRepository
    from app.rag.infrastructure.qdrant_repository import QdrantRepository

    suffix = uuid.uuid4().hex
    collection = f"mediflow_test_{suffix}"
    index = f"mediflow_test_{suffix}"
    qdrant_client = QdrantClient(url=QDRANT_URL, timeout=10, check_compatibility=False)
    es_client = Elasticsearch(ES_URL, request_timeout=10)
    qdrant = QdrantRepository(qdrant_client, collection_name=collection, vector_size=384)
    elasticsearch = ElasticsearchRepository(es_client, index_name=index)
    qdrant.ensure_ready()
    elasticsearch.ensure_ready()
    try:
        yield qdrant, elasticsearch, qdrant_client, es_client
    finally:
        try:
            if qdrant_client.collection_exists(collection):
                qdrant_client.delete_collection(collection)
        except Exception:
            pass
        try:
            if es_client.indices.exists(index=index):
                es_client.indices.delete(index=index)
        except Exception:
            pass
        qdrant_client.close()
        es_client.close()


def test_real_ingest_idempotent_and_retrieve(isolated_indexes) -> None:
    qdrant, elasticsearch, _, _ = isolated_indexes
    embeddings = HashEmbeddingService()
    ingestion = IngestionService(qdrant, elasticsearch, embeddings)
    document = _test_document()
    first = ingestion.ingest_documents([document])
    second = ingestion.ingest_documents([document])
    assert first.success and second.success
    assert qdrant.count() == first.chunk_count == second.chunk_count
    assert elasticsearch.count() == first.chunk_count

    retriever = HybridRetriever(
        SemanticRetriever(qdrant, embeddings),
        LexicalRetriever(elasticsearch),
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
    assert third.success
    hits = retriever.retrieve("Version two note", top_k=5, strategy="lexical")
    assert any(item.version == "2.0" for item in hits.results)


def test_concurrent_retrieval_is_isolated(isolated_indexes) -> None:
    qdrant, elasticsearch, _, _ = isolated_indexes
    embeddings = HashEmbeddingService()
    IngestionService(qdrant, elasticsearch, embeddings).ingest_documents([_test_document()])
    retriever = HybridRetriever(
        SemanticRetriever(qdrant, embeddings),
        LexicalRetriever(elasticsearch),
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
        embedding_model=embeddings.model_name,
        embedding_dimension=384,
        rrf_k=60,
        query_max_length=500,
    )
    with pytest.raises(KnowledgeBackendUnavailableError):
        retriever.retrieve("contact isolation", top_k=3, strategy="hybrid")
