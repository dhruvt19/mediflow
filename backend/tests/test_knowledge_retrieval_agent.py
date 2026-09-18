"""Knowledge Retrieval Agent unit tests with FakeLlmClient."""

from __future__ import annotations

import uuid

import pytest

from app.core.exceptions import KnowledgeBackendUnavailableError, LlmTimeoutError
from app.llm.fake import FakeLlmClient
from app.llm.prompts import PROMPT_KNOWLEDGE_QUERY_V1
from app.orchestration.state import WorkflowState
from app.rag.models import RankedPassage, RetrievalMetadata, RetrievalResult
from app.services.knowledge_retrieval_agent import (
    EmptyKnowledgeRetrievalApplicationService,
    KnowledgeRetrievalAgent,
)


def _state() -> WorkflowState:
    return WorkflowState(
        workflow_id=str(uuid.uuid4()),
        encounter_id=str(uuid.uuid4()),
        patient_id=str(uuid.uuid4()),
        intake_id=str(uuid.uuid4()),
        actor_id=str(uuid.uuid4()),
        records_context={
            "mock": False,
            "summary": "x",
            "source": "postgresql",
            "retrieved_at": "t",
            "patient_context": {
                "id": "p",
                "first_name": "A",
                "last_name": "B",
                "date_of_birth": "1990-01-01",
                "sex": "female",
            },
            "encounter_context": {
                "id": "e",
                "patient_id": "p",
                "assigned_doctor_id": "d",
                "status": "in_progress",
                "reason": "C. difficile isolation",
                "created_at": "t",
            },
            "intake_context": {
                "id": "i",
                "encounter_id": "e",
                "structured_fields": {"chief_complaint": "diarrhea after antibiotics"},
                "validation_status": "complete",
                "created_at": "t",
            },
            "clinical_documents": [],
            "appointments": [],
            "source_metadata": [],
        },
    )


def test_knowledge_agent_empty_retrieval_is_explicit() -> None:
    agent = KnowledgeRetrievalAgent(FakeLlmClient(), EmptyKnowledgeRetrievalApplicationService())
    result = agent.retrieve(_state())
    assert result["mock"] is False
    assert result["evidence_found"] is False
    assert result["passages"] == []
    assert result["prompt_version"] == PROMPT_KNOWLEDGE_QUERY_V1
    assert result["query"]


def test_knowledge_agent_preserves_citation_metadata() -> None:
    passage = RankedPassage(
        chunk_id="chunk-1",
        document_id="contact-isolation-sop",
        title="Contact Isolation",
        text="Use soap and water.",
        section="PPE",
        source="synthetic",
        version="1.0.0",
        effective_date="2024-01-01",
        document_type="sop",
        category="infection",
        department="nursing",
        tags=("isolation",),
        source_reference="contact-isolation-sop@1.0.0#0",
        semantic_score=0.1,
        lexical_score=0.2,
        semantic_rank=1,
        lexical_rank=1,
        fusion_score=0.3,
        rerank_score=0.4,
        final_rank=1,
    )

    class _Svc:
        def retrieve(self, query: str, **kwargs):  # noqa: ANN003
            return RetrievalResult(
                query=query,
                results=(passage,),
                retrieval_metadata=RetrievalMetadata(
                    query=query,
                    strategy="hybrid",
                    top_k=5,
                    candidate_k=5,
                    semantic_candidate_count=1,
                    lexical_candidate_count=1,
                    fused_candidate_count=1,
                    reranked=True,
                    final_result_count=1,
                    evidence_found=True,
                    embedding_model="x",
                    embedding_dimension=384,
                    reranker_model="y",
                    rrf_k=60,
                    retrieval_request_id="req-1",
                    latency_ms=1.0,
                ),
            )

    agent = KnowledgeRetrievalAgent(FakeLlmClient(), _Svc())
    result = agent.retrieve(_state())
    assert result["evidence_found"] is True
    assert result["passages"][0]["chunk_id"] == "chunk-1"
    assert result["passages"][0]["version"] == "1.0.0"
    assert result["passages"][0]["source_reference"] == "contact-isolation-sop@1.0.0#0"


def test_knowledge_agent_backend_failure_is_explicit() -> None:
    class _Boom:
        def retrieve(self, query: str, **kwargs):  # noqa: ANN003
            raise KnowledgeBackendUnavailableError()

    agent = KnowledgeRetrievalAgent(FakeLlmClient(), _Boom())
    with pytest.raises(KnowledgeBackendUnavailableError):
        agent.retrieve(_state())


def test_knowledge_agent_llm_failure_is_explicit() -> None:
    client = FakeLlmClient(fail_times=5, failure=LlmTimeoutError())
    agent = KnowledgeRetrievalAgent(client, EmptyKnowledgeRetrievalApplicationService())
    with pytest.raises(LlmTimeoutError):
        agent.retrieve(_state())
    assert len(client.calls) == 3
