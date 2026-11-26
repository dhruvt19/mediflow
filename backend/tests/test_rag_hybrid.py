"""Hybrid retrieval, ingestion idempotency, empty results, and failures."""

from __future__ import annotations

import pytest

from app.core.exceptions import (
    KnowledgeBackendUnavailableError,
    KnowledgeNotInitializedError,
    KnowledgeQueryInvalidError,
)
from app.rag.embeddings import HashEmbeddingService
from app.rag.generations import InMemoryGenerationRegistry
from app.rag.hybrid import HybridRetriever, fail_if_backend_unhealthy
from app.rag.ingestion import IngestionService
from app.rag.models import RetrievalFilters, SourceDocument
from app.rag.retrievers import LexicalRetriever, SemanticRetriever
from tests.rag_fakes import IdentityReranker, InMemoryLexicalIndex, InMemorySemanticIndex


def _document(document_id: str, text: str, **overrides: object) -> SourceDocument:
    payload = {
        "document_id": document_id,
        "title": document_id.replace("-", " ").title(),
        "source": "synthetic-hospital-knowledge",
        "document_type": "protocol",
        "version": "1.0",
        "effective_date": "2026-01-01",
        "category": "emergency",
        "department": "emergency",
        "tags": ("test",),
        "text": text,
        "relative_path": f"{document_id}.md",
    }
    payload.update(overrides)
    return SourceDocument(**payload)  # type: ignore[arg-type]


def _retriever(
    semantic: InMemorySemanticIndex,
    lexical: InMemoryLexicalIndex,
    generations: InMemoryGenerationRegistry,
    *,
    rerank: bool = False,
) -> HybridRetriever:
    embeddings = HashEmbeddingService()
    return HybridRetriever(
        SemanticRetriever(semantic, embeddings),
        LexicalRetriever(lexical),
        generations=generations,
        embedding_model=embeddings.model_name,
        embedding_dimension=embeddings.dimension,
        rrf_k=60,
        query_max_length=500,
        reranker=IdentityReranker() if rerank else None,
        rerank_candidates=10,
        reranker_model="identity-reranker-test" if rerank else None,
    )


def test_ingestion_is_idempotent_and_version_aware() -> None:
    semantic = InMemorySemanticIndex()
    lexical = InMemoryLexicalIndex()
    embeddings = HashEmbeddingService()
    generations = InMemoryGenerationRegistry()
    service = IngestionService(semantic, lexical, embeddings, generations=generations)
    document = _document(
        "contact-isolation-sop",
        "## PPE\n\nGown and gloves for contact isolation of C. difficile.\n",
    )
    first = service.ingest_documents([document])
    second = service.ingest_documents([document])
    assert first.success and first.outcome == "published"
    # Stage 3: an identical snapshot is a replay; nothing is rewritten.
    assert second.success and second.outcome == "unchanged"
    assert second.generation_id == first.generation_id
    assert semantic.count() == first.chunk_count == second.chunk_count
    assert lexical.count() == first.chunk_count

    updated = _document(
        "contact-isolation-sop",
        "## PPE\n\nUpdated gown and gloves text for contact isolation.\n",
        version="2.0",
    )
    third = service.ingest_documents([updated])
    assert third.success and third.outcome == "published"
    active = generations.active()
    assert active is not None and active.id == third.generation_id
    # The superseded version is gone from what readers see...
    assert {chunk.version for chunk in semantic.chunks_in(active.id)} == {"2.0"}
    assert {chunk.version for chunk in lexical.chunks_in(active.id)} == {"2.0"}
    # ...but its data is retained (retired) for in-flight readers and rollback.
    assert {chunk.version for chunk in semantic.chunks_in(first.generation_id)} == {"1.0"}


def test_hybrid_retrieval_returns_provenance_and_empty_evidence() -> None:
    semantic = InMemorySemanticIndex()
    lexical = InMemoryLexicalIndex()
    embeddings = HashEmbeddingService()
    generations = InMemoryGenerationRegistry()
    IngestionService(semantic, lexical, embeddings, generations=generations).ingest_documents(
        [
            _document(
                "contact-isolation-sop",
                "## PPE\n\nUse gown and gloves. Soap and water after C. difficile care.\n",
            ),
            _document(
                "airborne-isolation-sop",
                "## PPE\n\nUse a respirator for airborne isolation. Keep the door closed.\n",
                category="infection-control",
                department="infection-control",
            ),
        ]
    )
    retriever = _retriever(semantic, lexical, generations)
    result = retriever.retrieve("C. difficile gown and gloves", top_k=5)
    assert result.retrieval_metadata.evidence_found is True
    assert result.results[0].document_id == "contact-isolation-sop"
    assert result.results[0].version == "1.0"
    assert result.results[0].source_reference
    assert result.results[0].text.startswith("# ")

    active = generations.active()
    assert active is not None
    assert result.knowledge_generation_id == active.id

    # Stage 3: nothing published yet is "not initialized", never an empty answer.
    unpublished = HybridRetriever(
        SemanticRetriever(InMemorySemanticIndex(), HashEmbeddingService()),
        LexicalRetriever(InMemoryLexicalIndex()),
        generations=InMemoryGenerationRegistry(),
        embedding_model="hash-embedding-test",
        embedding_dimension=384,
        rrf_k=60,
        query_max_length=500,
    )
    with pytest.raises(KnowledgeNotInitializedError):
        unpublished.retrieve("contact isolation", top_k=5)

    empty = retriever.retrieve("zzzz unmatched", top_k=5, strategy="lexical")
    assert empty.results == ()
    assert empty.retrieval_metadata.evidence_found is False

    filtered = retriever.retrieve(
        "isolation respirator",
        top_k=5,
        filters=RetrievalFilters(document_type="policy"),
    )
    assert filtered.retrieval_metadata.evidence_found is False


def test_metadata_filter_applied_before_ranking() -> None:
    semantic = InMemorySemanticIndex()
    lexical = InMemoryLexicalIndex()
    embeddings = HashEmbeddingService()
    generations = InMemoryGenerationRegistry()
    IngestionService(semantic, lexical, embeddings, generations=generations).ingest_documents(
        [
            _document(
                "sepsis-early-recognition-protocol",
                "## Recognition\n\nFever and hypotension may indicate possible sepsis.\n",
                category="emergency",
            ),
            _document(
                "visitor-restriction-policy",
                "## Hours\n\nVisitor isolation limits during outbreaks are census caps.\n",
                document_type="policy",
                category="operations",
                department="administration",
            ),
        ]
    )
    retriever = _retriever(semantic, lexical, generations)
    result = retriever.retrieve(
        "isolation",
        top_k=5,
        filters=RetrievalFilters(category="operations"),
    )
    assert all(item.category == "operations" for item in result.results)


def test_reranker_reorders_fused_candidates() -> None:
    semantic = InMemorySemanticIndex()
    lexical = InMemoryLexicalIndex()
    embeddings = HashEmbeddingService()
    generations = InMemoryGenerationRegistry()
    IngestionService(semantic, lexical, embeddings, generations=generations).ingest_documents(
        [
            _document("doc-one", "## A\n\nalpha token unique-one\n"),
            _document("doc-two", "## B\n\nalpha token unique-two extra extra extra\n"),
        ]
    )
    retriever = _retriever(semantic, lexical, generations, rerank=True)
    result = retriever.retrieve("alpha token", top_k=2)
    assert result.retrieval_metadata.reranked is True
    assert result.results[0].rerank_score is not None
    assert [item.final_rank for item in result.results] == [1, 2]


def test_invalid_query_and_backend_policy() -> None:
    semantic = InMemorySemanticIndex()
    lexical = InMemoryLexicalIndex()
    retriever = _retriever(semantic, lexical, InMemoryGenerationRegistry())
    with pytest.raises(KnowledgeQueryInvalidError):
        retriever.retrieve(" ", top_k=5)
    fail_if_backend_unhealthy(True, True)
    with pytest.raises(KnowledgeBackendUnavailableError):
        fail_if_backend_unhealthy(False, True)
    with pytest.raises(KnowledgeBackendUnavailableError):
        fail_if_backend_unhealthy(True, False)


def test_partial_ingestion_failure_is_reported() -> None:
    semantic = InMemorySemanticIndex()
    lexical = InMemoryLexicalIndex()
    lexical.fail_upsert = True
    service = IngestionService(
        semantic, lexical, HashEmbeddingService(), generations=InMemoryGenerationRegistry()
    )
    report = service.ingest_documents(
        [_document("demo", "## X\n\nSome clinical protocol text about monitoring.\n")]
    )
    assert report.success is False
    assert report.partial_failure is True
    assert report.qdrant_ok is True
    assert report.elasticsearch_ok is False
