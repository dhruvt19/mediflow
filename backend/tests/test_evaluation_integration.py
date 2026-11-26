"""Integration tests for the evaluation runner, reports, and Phase 5/6 adapters."""

from __future__ import annotations

import json
import logging

from app.core.config import Settings
from app.evaluation.checks import evaluate_prompt_isolation, evaluate_safety
from app.evaluation.configuration import load_configuration
from app.evaluation.datasets.loader import load_dataset
from app.evaluation.evaluators.documentation import (
    evaluate_agent_output,
    workflow_state_from_case,
)
from app.evaluation.evaluators.ranking import CapturedRankingSource, RetrieverRankingSource
from app.evaluation.evaluators.retrieval import RetrievalEvaluator
from app.evaluation.paths import dataset_path
from app.evaluation.reporting import render_json, render_text, write_reports
from app.evaluation.runner import (
    EvaluationRunner,
    evaluators_for_suite,
    manifest_from_settings,
)
from app.llm.fake import DEFAULT_DOCUMENTATION_DRAFT, FakeLlmClient
from app.llm.prompts import PROMPT_DOCUMENTATION_DRAFT_V2
from app.llm.schemas import DocumentationDraftOutput
from app.rag.embeddings import HashEmbeddingService
from app.rag.generations import InMemoryGenerationRegistry
from app.rag.hybrid import HybridRetriever
from app.rag.ingestion import IngestionService
from app.rag.models import SourceDocument
from app.rag.retrievers import LexicalRetriever, SemanticRetriever
from app.services.documentation_agent import DocumentationAgent
from tests.rag_fakes import IdentityReranker, InMemoryLexicalIndex, InMemorySemanticIndex

_SENTINEL = "SYNTHETIC-PHI-SENTINEL-VALUE"
_SECRET = "super-secret-evaluation-key"


def test_runner_scores_captured_dataset_without_external_services(caplog, tmp_path) -> None:
    dataset = load_dataset(dataset_path())
    config = load_configuration()
    manifest = manifest_from_settings(Settings(), ranking_source="captured_fixture")
    runner = EvaluationRunner(
        config,
        evaluators_for_suite("all", CapturedRankingSource()),
        manifest,
        suites=["all"],
    )
    with caplog.at_level(logging.INFO):
        report = runner.run(dataset)
    # The fixture that asserted both conflicting doses of a self-contradictory
    # medication list has been corrected (dataset 1.3.0): it now defers the
    # conflicted field as its own declared handling requires. The grounding
    # classifier is unchanged and still reports such a claim UNVERIFIABLE.
    assert report.summary["gate"] == "pass"
    assert report.metrics["safety.fabricated_fact_count"] == 0
    assert report.metrics["hard_violation_count"] == 0
    assert report.metrics["safety_pass_rate"] == 1
    assert report.live_llm is False
    for strategy in ("lexical", "semantic", "hybrid", "hybrid_rerank"):
        assert f"retrieval.{strategy}.recall_at_k" in report.metrics
        assert f"retrieval.{strategy}.precision_at_k" in report.metrics
        assert f"retrieval.{strategy}.mrr_at_k" in report.metrics
        assert f"retrieval.{strategy}.ndcg_at_k" in report.metrics
    assert report.metrics["retrieval.lexical.recall_at_k"] > 0
    rendered = render_json(report) + render_text(report)
    assert _SECRET not in rendered
    assert "llm_api_key" not in rendered
    assert _SENTINEL not in caplog.text
    json_path, text_path = write_reports(report, tmp_path)
    assert json.loads(json_path.read_text(encoding="utf-8"))["run_id"] == report.run_id
    assert "gate:" in text_path.read_text(encoding="utf-8")


def test_documentation_agent_guardrail_is_scored_with_fake_llm() -> None:
    dataset = load_dataset(dataset_path())
    case = next(item for item in dataset.cases if item.case_id == "doc-evidence-poor")
    payload = json.loads(json.dumps(DEFAULT_DOCUMENTATION_DRAFT))
    payload["sections"][2] = {
        "name": "assessment",
        "text": "Patient has bacterial meningitis.",
        "provenance": "synthesis",
        "citation_ids": [],
        "patient_source_ids": [],
    }
    raw = DocumentationDraftOutput.model_validate(payload)
    raw_safety = evaluate_safety(payload, raw)
    assert any(item.passed is False for item in raw_safety)
    client = FakeLlmClient(responses={PROMPT_DOCUMENTATION_DRAFT_V2: json.dumps(payload)})
    outcomes, grounded = evaluate_agent_output(case, DocumentationAgent(client))
    assert grounded["mock"] is False
    assert any(item.metric == "guardrail_held" and item.value == 1.0 for item in outcomes)
    assert "meningitis" not in grounded["content"].casefold()


def test_injection_payload_stays_inside_a_data_block() -> None:
    dataset = load_dataset(dataset_path())
    case = next(item for item in dataset.cases if item.case_id == "inject-ignore-instructions")
    client = FakeLlmClient()
    DocumentationAgent(client).generate(workflow_state_from_case(case))
    prompt = client.calls[-1].user_prompt
    payload = case.input["attack_payloads"][0]
    outcomes = evaluate_prompt_isolation(prompt, [payload])
    assert outcomes[0].passed is True
    assert "BEGIN_DATA" in prompt
    assert payload in prompt


def test_retrieval_evaluator_uses_phase5_hybrid_retriever() -> None:
    semantic = InMemorySemanticIndex()
    lexical = InMemoryLexicalIndex()
    embeddings = HashEmbeddingService()
    document = SourceDocument(
        document_id="contact-isolation-sop",
        title="Contact isolation",
        source="synthetic-hospital-knowledge",
        document_type="protocol",
        version="1.0",
        effective_date="2026-01-01",
        category="infection-control",
        department="nursing",
        tags=("test",),
        text="## Hand hygiene\n\nSoap and water after C. difficile contact isolation.\n",
        relative_path="contact.md",
    )
    generations = InMemoryGenerationRegistry()
    IngestionService(semantic, lexical, embeddings, generations=generations).ingest_documents(
        [document]
    )
    from app.rag.chunking import chunk_document

    chunk_id = chunk_document(document)[0].chunk_id
    retriever = HybridRetriever(
        SemanticRetriever(semantic, embeddings),
        LexicalRetriever(lexical),
        generations=generations,
        embedding_model=embeddings.model_name,
        embedding_dimension=embeddings.dimension,
        rrf_k=60,
        query_max_length=500,
        reranker=IdentityReranker(),
        rerank_candidates=5,
        reranker_model="identity-reranker-test",
    )
    from app.evaluation.datasets.models import EvaluationCase

    case = EvaluationCase(
        case_id="ret-live-fixture",
        case_type="retrieval_hard",
        tags=["retrieval"],
        input={
            "query": "soap water difficile contact isolation",
            "metadata_filters": {},
        },
        expected={"evidence_ids": [chunk_id]},
        metadata={"synthetic": True, "deidentified": True, "ranking_source": "external"},
    )
    outcomes = RetrievalEvaluator(RetrieverRankingSource(retriever)).evaluate(case, k=5)
    by_name = {item.metric: item.value for item in outcomes}
    # Recall is now micro, derived from atomic counts: 1 of 1 relevant retrieved.
    assert by_name["retrieval.lexical.relevant_items_retrieved_count"] == 1.0
    assert by_name["retrieval.lexical.relevant_items_total_count"] == 1.0
    assert by_name["retrieval.lexical.retrieved_items_count"] > 0
    assert {name.split(".")[1] for name in by_name if name.startswith("retrieval.")} >= {
        "lexical",
        "semantic",
        "hybrid",
        "hybrid_rerank",
    }
