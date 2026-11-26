"""API tests for knowledge retrieval using an in-process fake runtime."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi.testclient import TestClient

from app.main import app
from app.rag.embeddings import HashEmbeddingService
from app.rag.generations import InMemoryGenerationRegistry
from app.rag.hybrid import HybridRetriever
from app.rag.ingestion import IngestionService
from app.rag.models import (
    BackendHealth,
    RetrievalFilters,
    RetrievalResult,
    SourceDocument,
)
from app.rag.retrievers import LexicalRetriever, SemanticRetriever
from tests.conftest import auth_header
from tests.rag_fakes import InMemoryLexicalIndex, InMemorySemanticIndex


@dataclass
class _StubRuntime:
    retriever: HybridRetriever
    fail: bool = False

    def health(self) -> tuple[BackendHealth, BackendHealth]:
        if self.fail:
            return (
                BackendHealth("qdrant", False, True, False, "unreachable"),
                BackendHealth("elasticsearch", False, True, False, "unreachable"),
            )
        return (
            BackendHealth("qdrant", True, True, True, "ok"),
            BackendHealth("elasticsearch", True, True, True, "ok"),
        )

    def retrieve(self, query: str, **kwargs) -> RetrievalResult:
        if self.fail:
            from app.core.exceptions import KnowledgeBackendUnavailableError

            raise KnowledgeBackendUnavailableError("Qdrant is unavailable.")
        filters = kwargs.get("filters") or RetrievalFilters()
        return self.retriever.retrieve(
            query,
            top_k=kwargs.get("top_k", 5),
            filters=filters,
            strategy=kwargs.get("strategy", "hybrid"),
            candidate_k=kwargs.get("candidate_k"),
            rerank=kwargs.get("rerank", True),
        )

    def close(self) -> None:
        return None


def _runtime() -> _StubRuntime:
    semantic = InMemorySemanticIndex()
    lexical = InMemoryLexicalIndex()
    embeddings = HashEmbeddingService()
    generations = InMemoryGenerationRegistry()
    IngestionService(semantic, lexical, embeddings, generations=generations).ingest_documents(
        [
            SourceDocument(
                document_id="contact-isolation-sop",
                title="Contact Isolation",
                source="synthetic-hospital-knowledge",
                document_type="sop",
                version="1.0",
                effective_date="2026-03-01",
                category="infection-control",
                department="infection-control",
                tags=("isolation",),
                text="## PPE\n\nGown and gloves for C. difficile contact isolation.\n",
                relative_path="contact.md",
            )
        ]
    )
    retriever = HybridRetriever(
        SemanticRetriever(semantic, embeddings),
        LexicalRetriever(lexical),
        generations=generations,
        embedding_model=embeddings.model_name,
        embedding_dimension=embeddings.dimension,
        rrf_k=60,
        query_max_length=500,
    )
    return _StubRuntime(retriever=retriever)


def test_retrieve_requires_authentication(client: TestClient) -> None:
    response = client.post("/api/v1/knowledge/retrieve", json={"query": "contact isolation"})
    assert response.status_code == 401
    assert "stack" not in response.text.lower()


def test_doctor_can_retrieve_and_gets_provenance(client: TestClient, doctor_user) -> None:
    app.state.rag_runtime = _runtime()
    try:
        response = client.post(
            "/api/v1/knowledge/retrieve",
            json={"query": "C. difficile gown gloves", "top_k": 5},
            headers=auth_header(doctor_user),
        )
        assert response.status_code == 200
        body = response.json()
        assert body["retrieval_metadata"]["evidence_found"] is True
        assert body["results"][0]["document_id"] == "contact-isolation-sop"
        assert body["results"][0]["version"] == "1.0"
        assert body["results"][0]["source_reference"]
        assert "C. difficile" in body["results"][0]["text"]
    finally:
        app.state.rag_runtime = None


def test_admin_can_retrieve(client: TestClient, admin_user) -> None:
    app.state.rag_runtime = _runtime()
    try:
        response = client.post(
            "/api/v1/knowledge/retrieve",
            json={"query": "contact isolation"},
            headers=auth_header(admin_user),
        )
        assert response.status_code == 200
    finally:
        app.state.rag_runtime = None


def test_rejects_raw_dsl_and_excessive_top_k(client: TestClient, doctor_user) -> None:
    app.state.rag_runtime = _runtime()
    try:
        headers = auth_header(doctor_user)
        dsl = client.post(
            "/api/v1/knowledge/retrieve",
            json={"query": "contact isolation", "filters": {"bool": {"must": []}}},
            headers=headers,
        )
        assert dsl.status_code == 422
        too_big = client.post(
            "/api/v1/knowledge/retrieve",
            json={"query": "contact isolation", "top_k": 99},
            headers=headers,
        )
        assert too_big.status_code == 422
    finally:
        app.state.rag_runtime = None


def test_backend_failure_is_structured(client: TestClient, doctor_user) -> None:
    runtime = _runtime()
    runtime.fail = True
    app.state.rag_runtime = runtime
    try:
        response = client.post(
            "/api/v1/knowledge/retrieve",
            json={"query": "contact isolation"},
            headers=auth_header(doctor_user),
        )
        assert response.status_code == 503
        body = response.json()
        assert body["error_code"] == "knowledge_backend_unavailable"
        assert "Traceback" not in response.text
    finally:
        app.state.rag_runtime = None


def test_knowledge_health_is_independent_of_app_health(client: TestClient) -> None:
    app_health = client.get("/api/v1/health")
    assert app_health.status_code == 200
    assert app_health.json()["status"] == "ok"
    app.state.rag_runtime = _runtime()
    try:
        rag_health = client.get("/api/v1/knowledge/health")
        assert rag_health.status_code == 200
        assert rag_health.json()["status"] == "ok"
    finally:
        app.state.rag_runtime = None
