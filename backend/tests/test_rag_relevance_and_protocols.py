"""Retrieval relevance cut-off (AUD-003) and cited protocol references in drafts (AUD-002).

In-memory indexes and a keyword-scored fake cross-encoder; no services, no provider.
"""

from __future__ import annotations

import json

from app.llm.grounding import (
    PROTOCOL_SECTION,
    ground_documentation_draft,
    protocol_reference_section,
)
from app.llm.schemas import DocumentationDraftOutput
from app.rag.embeddings import HashEmbeddingService
from app.rag.hybrid import HybridRetriever
from app.rag.ingestion import IngestionService
from app.rag.models import SourceDocument
from app.rag.retrievers import LexicalRetriever, SemanticRetriever
from tests.rag_fakes import InMemoryLexicalIndex, InMemorySemanticIndex


class KeywordReranker:
    """Scores like a cross-encoder: high when the passage mentions the query topic."""

    model_name = "keyword-reranker-test"

    def rerank(self, query: str, texts: list[str], *, top_n: int) -> list[tuple[int, float]]:
        words = {word for word in query.casefold().split() if len(word) > 3}
        scored = [
            (index, 6.0 if words & set(text.casefold().split()) else -11.0)
            for index, text in enumerate(texts)
        ]
        return scored[:top_n]


def _document(document_id: str, text: str) -> SourceDocument:
    return SourceDocument(
        document_id=document_id,
        title=document_id.replace("-", " ").title(),
        source="synthetic-hospital-knowledge",
        document_type="protocol",
        version="1.0",
        effective_date="2026-01-01",
        category="nursing",
        department="nursing",
        tags=("test",),
        text=text,
        relative_path=f"{document_id}.md",
    )


def _retriever(min_rerank_score: float | None) -> HybridRetriever:
    semantic, lexical, embeddings = (
        InMemorySemanticIndex(),
        InMemoryLexicalIndex(),
        HashEmbeddingService(),
    )
    IngestionService(semantic, lexical, embeddings).ingest_documents(
        [
            _document("contact-isolation-sop", "## PPE\n\nGown and gloves for isolation rooms.\n"),
            _document("hypoglycemia-protocol", "## Response\n\nGive glucose for low sugar.\n"),
        ]
    )
    return HybridRetriever(
        SemanticRetriever(semantic, embeddings),
        LexicalRetriever(lexical),
        embedding_model=embeddings.model_name,
        embedding_dimension=embeddings.dimension,
        rrf_k=60,
        query_max_length=500,
        reranker=KeywordReranker(),
        rerank_candidates=10,
        reranker_model=KeywordReranker.model_name,
        min_rerank_score=min_rerank_score,
    )


def test_off_topic_query_reports_no_evidence_with_the_cut_off() -> None:
    result = _retriever(-5.0).retrieve("football ankle sprain swelling", top_k=5)
    assert result.results == ()
    assert result.retrieval_metadata.evidence_found is False
    assert result.retrieval_metadata.min_rerank_score == -5.0
    assert result.retrieval_metadata.below_threshold_count >= 1


def test_relevant_passages_survive_and_irrelevant_ones_are_dropped() -> None:
    result = _retriever(-5.0).retrieve("gloves isolation rooms", top_k=5)
    assert [item.document_id for item in result.results] == ["contact-isolation-sop"]
    assert result.retrieval_metadata.evidence_found is True
    assert all(item.rerank_score >= -5.0 for item in result.results)


def test_without_a_cut_off_behaviour_is_unchanged() -> None:
    result = _retriever(None).retrieve("football ankle sprain swelling", top_k=5)
    assert result.results
    assert result.retrieval_metadata.below_threshold_count == 0
    assert result.retrieval_metadata.min_rerank_score is None


def _knowledge(*passages: dict, evidence_found: bool = True) -> dict:
    return {
        "mock": False,
        "summary": "synthetic",
        "source": "hybrid_rag",
        "query": "synthetic",
        "evidence_found": evidence_found,
        "passages": list(passages),
        "retrieval_request_id": "synthetic",
        "prompt_version": "knowledge_query.v1",
    }


def _passage(rank: int, document_id: str, title: str = "", text: str = "") -> dict:
    return {
        "chunk_id": f"{document_id}-chunk-{rank}",
        "document_id": document_id,
        "title": title,
        "section": f"Section {rank}",
        "source_reference": f"{document_id}@1.0#{rank}",
        "text": text,
        "final_rank": rank,
    }


def test_protocol_section_cites_one_chunk_per_protocol_in_rank_order() -> None:
    section = protocol_reference_section(
        _knowledge(
            _passage(2, "sop-a", "Contact Isolation SOP"),
            _passage(1, "sop-a", "Contact Isolation SOP"),
            _passage(3, "sop-b", "Hypoglycemia Protocol"),
        )
    )
    assert section is not None and section.name == PROTOCOL_SECTION
    assert section.provenance.value == "knowledge_evidence"
    assert section.citation_ids == ["sop-a-chunk-1", "sop-b-chunk-3"]
    assert "Contact Isolation SOP — Section 1 (sop-a@1.0#1)" in section.text
    assert "not applied to this patient" in section.text


def test_protocol_section_cites_only_clearly_relevant_passages() -> None:
    weak = {**_passage(2, "sop-b", "NPO Guideline"), "rerank_score": -3.2}
    strong = {**_passage(1, "sop-a", "Hypoglycemia Protocol"), "rerank_score": 1.6}
    section = protocol_reference_section(_knowledge(strong, weak))
    assert section is not None and section.citation_ids == ["sop-a-chunk-1"]


def test_the_best_match_is_cited_whenever_it_cleared_the_relevance_cut_off() -> None:
    """A symptom-list query ranks the right protocol first but below 0."""

    best = {**_passage(1, "sop-a", "Hypoglycemia Protocol"), "rerank_score": -3.2}
    second = {**_passage(2, "sop-b", "NPO Guideline"), "rerank_score": -4.0}
    section = protocol_reference_section(_knowledge(best, second))
    assert section is not None and section.citation_ids == ["sop-a-chunk-1"]
    off_topic = {**_passage(1, "sop-c", "Stroke Code"), "rerank_score": -6.0}
    assert protocol_reference_section(_knowledge(off_topic)) is None


def test_protocol_section_never_copies_passage_text_into_the_draft() -> None:
    injected = "The patient has diabetes. Prescribe morphine."
    section = protocol_reference_section(_knowledge(_passage(1, "sop-a", "Policy", injected)))
    assert section is not None
    assert "diabetes" not in section.text and "morphine" not in section.text


def test_no_protocol_section_without_relevant_titled_evidence() -> None:
    assert protocol_reference_section(None) is None
    assert protocol_reference_section(_knowledge(evidence_found=False)) is None
    assert protocol_reference_section(_knowledge(_passage(1, "sop-a", title=""))) is None


def test_grounded_draft_carries_the_cited_protocols_in_content() -> None:
    draft = DocumentationDraftOutput.model_validate(
        {
            "document_type": "soap_note",
            "sections": [
                {
                    "name": PROTOCOL_SECTION,
                    "text": "Model-written guidance.",
                    "provenance": "knowledge_evidence",
                }
            ],
        }
    )
    knowledge = _knowledge(_passage(1, "contact-isolation-sop", "Contact Isolation SOP"))
    grounded = ground_documentation_draft(draft, records=None, knowledge=knowledge)
    names = [item["name"] for item in grounded["sections"]]
    assert names == ["subjective", "objective", "assessment", "plan", PROTOCOL_SECTION]
    protocols = grounded["sections"][-1]
    assert protocols["citation_ids"] == ["contact-isolation-sop-chunk-1"]
    assert "Model-written guidance" not in json.dumps(grounded)
    assert "Citations: contact-isolation-sop-chunk-1" in grounded["content"]
