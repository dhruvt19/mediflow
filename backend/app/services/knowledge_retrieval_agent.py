"""Phase 6 Knowledge Retrieval Agent.

LLM formulates a query; Phase 5 ``KnowledgeRetrievalApplicationService``
retrieves. This agent never queries Elasticsearch, Qdrant, or PostgreSQL.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from app.core.config import get_settings
from app.core.exceptions import KnowledgeBackendUnavailableError, KnowledgeNotInitializedError
from app.core.logging import get_logger
from app.llm.minimisation import age_in_years
from app.llm.prompts import (
    KNOWLEDGE_QUERY_SYSTEM,
    PROMPT_KNOWLEDGE_QUERY,
    wrap_data_block,
)
from app.llm.schemas import KnowledgeQueryOutput
from app.llm.structured import complete_structured
from app.llm.types import LlmRequest
from app.orchestration.state import (
    KnowledgePassageState,
    KnowledgeRetrievalResult,
    WorkflowState,
)
from app.rag.models import RankedPassage, RetrievalResult
from app.services.knowledge_retrieval_service import KnowledgeSearchService

logger = get_logger(__name__)

AGENT_NAME = "knowledge_retrieval"


class EmptyKnowledgeRetrievalApplicationService:
    """Used when no RagRuntime is bound (default pytest graph). Empty ≠ fabricated."""

    def retrieve(
        self,
        query: str,
        *,
        top_k: int,
        filters: dict[str, object] | None = None,
        strategy: str = "hybrid",
        candidate_k: int | None = None,
    ) -> RetrievalResult:
        from app.rag.models import RetrievalMetadata

        _ = filters, strategy, candidate_k
        return RetrievalResult(
            query=query,
            results=(),
            retrieval_metadata=RetrievalMetadata(
                query=query,
                strategy="hybrid",
                top_k=top_k,
                candidate_k=top_k,
                semantic_candidate_count=0,
                lexical_candidate_count=0,
                fused_candidate_count=0,
                reranked=False,
                final_result_count=0,
                evidence_found=False,
                embedding_model="none",
                embedding_dimension=0,
                reranker_model=None,
                rrf_k=60,
                retrieval_request_id="empty-knowledge",
                latency_ms=0.0,
            ),
        )


class KnowledgeRetrievalAgent:
    def __init__(
        self,
        llm_client: object,
        knowledge_service: KnowledgeSearchService,
    ) -> None:
        self._llm = llm_client
        self._knowledge = knowledge_service

    def retrieve(self, state: WorkflowState) -> KnowledgeRetrievalResult:
        settings = get_settings()
        query_output, llm_result = complete_structured(
            self._llm,
            LlmRequest(
                agent_name=AGENT_NAME,
                prompt_version=PROMPT_KNOWLEDGE_QUERY,
                system_prompt=KNOWLEDGE_QUERY_SYSTEM,
                user_prompt=_build_user_prompt(state),
                workflow_id=state.get("workflow_id"),
                case_id=state.get("case_id"),
            ),
            KnowledgeQueryOutput,
        )
        try:
            retrieval = self._knowledge.retrieve(
                query_output.query,
                top_k=settings.rag_top_k,
                candidate_k=settings.rag_candidate_k,
            )
        except (KnowledgeBackendUnavailableError, KnowledgeNotInitializedError):
            logger.warning(
                "Knowledge retrieval backend failed (workflow_id=%s, prompt_version=%s)",
                state.get("workflow_id"),
                PROMPT_KNOWLEDGE_QUERY,
            )
            raise

        return _to_state_result(retrieval, prompt_version=llm_result.prompt_version)


def _build_user_prompt(state: WorkflowState) -> str:
    records: Mapping[str, Any] = state.get("records_context") or {}
    patient = records.get("patient_context") or {}
    encounter = records.get("encounter_context") or {}
    intake = records.get("intake_context") or {}
    encounter_block = json.dumps(
        {
            "reason": encounter.get("reason"),
            "status": encounter.get("status"),
        },
        default=str,
    )
    intake_fields = intake.get("structured_fields") if isinstance(intake, dict) else {}
    intake_block = json.dumps(intake_fields or {}, default=str)
    patient_block = json.dumps(
        {
            "sex": patient.get("sex") if isinstance(patient, dict) else None,
            # Demographics needed for query context; age, never the exact birth date (AUD-008).
            "age_years": age_in_years(patient.get("date_of_birth"))
            if isinstance(patient, dict)
            else None,
        },
        default=str,
    )
    return "\n\n".join(
        [
            wrap_data_block("encounter", encounter_block),
            wrap_data_block("intake", intake_block),
            wrap_data_block("patient_record", patient_block),
            "Formulate one knowledge-base search query from the DATA above.",
        ]
    )


def _to_state_result(
    retrieval: RetrievalResult, *, prompt_version: str
) -> KnowledgeRetrievalResult:
    passages = [_passage_dict(item) for item in retrieval.results]
    metadata = retrieval.retrieval_metadata
    return KnowledgeRetrievalResult(
        mock=False,
        summary=(
            "knowledge evidence found" if metadata.evidence_found else "no knowledge evidence found"
        ),
        source="hybrid_rag",
        query=retrieval.query,
        evidence_found=metadata.evidence_found,
        passages=passages,
        retrieval_request_id=metadata.retrieval_request_id,
        prompt_version=prompt_version,
    )


def _passage_dict(passage: RankedPassage) -> KnowledgePassageState:
    return {
        "chunk_id": passage.chunk_id,
        "document_id": passage.document_id,
        "title": passage.title,
        "text": passage.text,
        "section": passage.section,
        "source": passage.source,
        "version": passage.version,
        "effective_date": passage.effective_date,
        "document_type": passage.document_type,
        "category": passage.category,
        "department": passage.department,
        "tags": list(passage.tags),
        "source_reference": passage.source_reference,
        "semantic_score": passage.semantic_score,
        "lexical_score": passage.lexical_score,
        "semantic_rank": passage.semantic_rank,
        "lexical_rank": passage.lexical_rank,
        "fusion_score": passage.fusion_score,
        "rerank_score": passage.rerank_score,
        "final_rank": passage.final_rank,
        "content_sha256": passage.content_sha256,
        "index_generation": passage.index_generation,
    }
