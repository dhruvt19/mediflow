"""Real Qdrant + Elasticsearch path into Phase 6 agents.

Default pytest GraphRuntime omits ``knowledge_app_service`` and therefore
uses ``EmptyKnowledgeRetrievalApplicationService``. This module is the
explicit live-backend proof that non-empty Hybrid RAG evidence can reach
the Documentation Agent. It uses isolated index names, never the
development ``mediflow_knowledge`` collection/index, and never the
approved golden labels.
"""

from __future__ import annotations

import json
import uuid

import pytest

from app.llm.citation_grounding import CitationGroundingValidator
from app.llm.fake import DEFAULT_DOCUMENTATION_DRAFT, FakeLlmClient
from app.llm.prompts import PROMPT_DOCUMENTATION_DRAFT, PROMPT_KNOWLEDGE_QUERY
from app.llm.schemas import DocumentationDraftOutput
from app.orchestration.graph import GraphFactory
from app.rag.embeddings import HashEmbeddingService
from app.rag.hybrid import HybridRetriever, fail_if_backend_unhealthy
from app.rag.ingestion import IngestionService
from app.rag.models import RetrievalFilters, RetrievalResult, RetrievalStrategy
from app.rag.retrievers import LexicalRetriever, SemanticRetriever
from app.services.documentation_agent import DocumentationAgent
from app.services.knowledge_retrieval_agent import (
    EmptyKnowledgeRetrievalApplicationService,
    KnowledgeRetrievalAgent,
)
from app.services.knowledge_retrieval_service import KnowledgeRetrievalApplicationService
from tests.test_knowledge_retrieval_agent import _state
from tests.test_rag_integration import (
    _backends_available,
    _test_document,
    elasticsearch_client,
    qdrant_client,
    vector_test_operator,
)

pytestmark = pytest.mark.skipif(
    not _backends_available(),
    reason="Qdrant and Elasticsearch are not available for RAG integration tests",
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


class _IsolatedRagRuntime:
    """RagRuntime-compatible wrapper over isolated real backends."""

    def __init__(self, retriever: HybridRetriever, qdrant: object, elasticsearch: object) -> None:
        self.retriever = retriever
        self.qdrant = qdrant
        self.elasticsearch = elasticsearch

    def health(self):
        return self.qdrant.health(), self.elasticsearch.health()

    def retrieve(
        self,
        query: str,
        *,
        top_k: int,
        filters: RetrievalFilters | None = None,
        strategy: RetrievalStrategy = "hybrid",
        candidate_k: int | None = None,
        rerank: bool = True,
    ) -> RetrievalResult:
        qdrant, elasticsearch = self.health()
        fail_if_backend_unhealthy(qdrant.reachable, elasticsearch.reachable)
        return self.retriever.retrieve(
            query,
            top_k=top_k,
            filters=filters,
            strategy=strategy,
            candidate_k=candidate_k,
            rerank=rerank,
        )


def test_default_graph_factory_uses_empty_knowledge_service() -> None:
    factory = GraphFactory()
    assert isinstance(
        factory._knowledge_retrieval_service._knowledge,  # noqa: SLF001
        EmptyKnowledgeRetrievalApplicationService,
    )


def test_real_qdrant_elasticsearch_knowledge_reaches_documentation_draft(
    isolated_indexes,
) -> None:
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
    service = KnowledgeRetrievalApplicationService(
        _IsolatedRagRuntime(retriever, qdrant, elasticsearch)  # type: ignore[arg-type]
    )
    llm = FakeLlmClient(
        responses={
            PROMPT_KNOWLEDGE_QUERY: json.dumps(
                {"query": "C. difficile contact isolation PPE soap water sporicidal"}
            )
        }
    )
    knowledge_agent = KnowledgeRetrievalAgent(llm, service)
    state = _state()
    knowledge = knowledge_agent.retrieve(state)

    assert knowledge["mock"] is False
    assert knowledge["evidence_found"] is True
    assert knowledge["passages"]
    chunk_id = knowledge["passages"][0]["chunk_id"]
    assert chunk_id
    assert knowledge["passages"][0]["document_id"] == "contact-isolation-sop"
    assert "soap and water" in knowledge["passages"][0]["text"].casefold()
    assert knowledge["source"] == "hybrid_rag"

    state["knowledge_context"] = knowledge
    draft_payload = json.loads(json.dumps(DEFAULT_DOCUMENTATION_DRAFT))
    draft_payload["sections"][0] = {
        "name": "subjective",
        "text": "Contact isolation PPE guidance from retrieved hospital knowledge.",
        "provenance": "knowledge_evidence",
        "citation_ids": [chunk_id],
        "patient_source_ids": [],
    }
    documentation_llm = FakeLlmClient(
        responses={PROMPT_DOCUMENTATION_DRAFT: json.dumps(draft_payload)}
    )
    documentation = DocumentationAgent(documentation_llm).generate(state)

    subjective = next(item for item in documentation["sections"] if item["name"] == "subjective")
    raw_section = DocumentationDraftOutput.model_validate(draft_payload).sections[0]
    assessment = CitationGroundingValidator(knowledge).evaluate(raw_section)
    assert assessment.citations[0].valid and not assessment.claim_supported
    # Retrieved evidence reaches the actual model request; SEC-003 prevents a
    # valid ID alone from certifying its generated, unestablished prose.
    assert chunk_id in documentation_llm.calls[0].user_prompt
    assert json.dumps(knowledge["passages"][0]["text"]) in documentation_llm.calls[0].user_prompt
    assert subjective["citation_ids"] == []
    assert subjective["provenance"] == "insufficient_evidence"
    assert documentation["mock"] is False
    assert documentation["document_insufficient"]
    assert raw_section.text not in documentation["content"]
    # The model's citation never certifies its own prose (SEC-003). The chunk is
    # cited only by the system-built protocol reference section (AUD-002).
    cited_by = {
        item["name"] for item in documentation["sections"] if chunk_id in item["citation_ids"]
    }
    assert cited_by <= {"relevant_protocols"}
