"""Unit tests for parsing, chunking, identifiers, fusion, and query rules."""

from __future__ import annotations

import pytest

from app.core.exceptions import KnowledgeIngestionError, KnowledgeQueryInvalidError
from app.rag.chunking import chunk_document
from app.rag.evaluation import mrr_at_k, precision_at_k, recall_at_k
from app.rag.filters import filters_from_mapping
from app.rag.fusion import reciprocal_rank_fusion
from app.rag.ids import make_chunk_id
from app.rag.models import DocumentChunk, RetrievedCandidate, SourceDocument
from app.rag.parsing import parse_source_text
from app.rag.query import normalize_query, validate_top_k


def _doc(**overrides: object) -> SourceDocument:
    payload = {
        "document_id": "demo-protocol",
        "title": "Demo Protocol",
        "source": "synthetic-hospital-knowledge",
        "document_type": "protocol",
        "version": "1.0",
        "effective_date": "2026-01-01",
        "category": "emergency",
        "department": "emergency",
        "tags": ("demo",),
        "text": "",
        "relative_path": "demo.md",
    }
    payload.update(overrides)
    return SourceDocument(**payload)  # type: ignore[arg-type]


def _chunk(chunk_id: str, document_id: str = "doc-a", text: str = "body") -> DocumentChunk:
    return DocumentChunk(
        chunk_id=chunk_id,
        document_id=document_id,
        chunk_index=0,
        text=text,
        title="T",
        section="S",
        document_type="protocol",
        category="emergency",
        department="emergency",
        version="1.0",
        effective_date="2026-01-01",
        source="synthetic",
        tags=(),
        source_reference=f"{document_id}@1.0#0",
    )


def test_parse_source_text_reads_frontmatter() -> None:
    raw = """---
document_id: demo-protocol
title: Demo Protocol
source: synthetic-hospital-knowledge
document_type: protocol
version: "1.0"
effective_date: 2026-01-01
category: emergency
department: emergency
tags: [demo, safety]
---

# Demo Protocol

Hello world.
"""
    document = parse_source_text(raw, relative_path="demo.md")
    assert document.document_id == "demo-protocol"
    assert document.tags == ("demo", "safety")
    assert "Hello world" in document.text


def test_parse_rejects_missing_frontmatter() -> None:
    with pytest.raises(KnowledgeIngestionError):
        parse_source_text("# No frontmatter\n", relative_path="bad.md")


def test_chunk_ids_are_deterministic() -> None:
    first = make_chunk_id("sepsis-early-recognition-protocol", "1.0", 0)
    second = make_chunk_id("sepsis-early-recognition-protocol", "1.0", 0)
    other = make_chunk_id("sepsis-early-recognition-protocol", "1.1", 0)
    assert first == second
    assert first != other


def test_chunking_preserves_headings_and_provenance() -> None:
    body = """
# Demo Protocol

## Recognition

This section describes recognition criteria in enough detail that the chunker
keeps the heading with the paragraph. Repeated sentences expand the block.

## Procedure

1. Do the first step of the procedure.
2. Do the second step of the procedure.
3. Do the third step of the procedure.
"""
    chunks = chunk_document(_doc(text=body))
    assert chunks
    assert chunks[0].document_id == "demo-protocol"
    assert chunks[0].version == "1.0"
    assert chunks[0].chunk_id == make_chunk_id("demo-protocol", "1.0", 0)
    assert "## Recognition" in chunks[0].text or "## Procedure" in chunks[0].text


def test_chunking_groups_numbered_steps() -> None:
    body = """
## Procedure

1. First step stays with the group.

2. Second step stays with the group.

3. Third step stays with the group.
"""
    chunks = chunk_document(_doc(text=body))
    combined = "\n".join(chunk.text for chunk in chunks)
    assert "First step" in combined
    assert "Third step" in combined


def test_query_normalization_and_limits() -> None:
    assert normalize_query("  hello   world  ", max_length=100) == "hello world"
    with pytest.raises(KnowledgeQueryInvalidError):
        normalize_query("hi", max_length=100)
    with pytest.raises(KnowledgeQueryInvalidError):
        validate_top_k(99, maximum=20)


def test_filters_reject_raw_dsl_keys_at_mapping_layer() -> None:
    with pytest.raises(KnowledgeQueryInvalidError):
        filters_from_mapping({"bool": {"must": []}})
    filters = filters_from_mapping({"category": "emergency", "tags": ["sepsis"]})
    assert filters.category == "emergency"
    assert filters.tags == ("sepsis",)


def test_rrf_deduplicates_by_chunk_id_and_is_deterministic() -> None:
    shared = _chunk("chunk-shared", "doc-a")
    only_semantic = _chunk("chunk-sem", "doc-b")
    only_lexical = _chunk("chunk-lex", "doc-c")
    semantic = [
        RetrievedCandidate(chunk=only_semantic, score=0.9, rank=1, backend="qdrant"),
        RetrievedCandidate(chunk=shared, score=0.2, rank=2, backend="qdrant"),
    ]
    lexical = [
        RetrievedCandidate(chunk=shared, score=12.0, rank=1, backend="elasticsearch"),
        RetrievedCandidate(chunk=only_lexical, score=3.0, rank=2, backend="elasticsearch"),
    ]
    first = reciprocal_rank_fusion([semantic, lexical], rrf_k=60)
    second = reciprocal_rank_fusion([semantic, lexical], rrf_k=60)
    ids = [item[0].chunk_id for item in first]
    assert ids == [item[0].chunk_id for item in second]
    assert ids[0] == "chunk-shared"
    extras = {item[0].chunk_id: item[2] for item in first}
    assert extras["chunk-shared"]["semantic_rank"] == 2
    assert extras["chunk-shared"]["lexical_rank"] == 1


def test_metrics_definitions() -> None:
    retrieved = ["a", "x", "b"]
    relevant = {"a", "b", "c"}
    assert precision_at_k(retrieved, relevant, 3) == pytest.approx(2 / 3)
    assert recall_at_k(retrieved, relevant, 3) == pytest.approx(2 / 3)
    assert mrr_at_k(retrieved, relevant, 3) == pytest.approx(1.0)
    assert mrr_at_k(["x", "y", "a"], relevant, 3) == pytest.approx(1 / 3)
    assert recall_at_k([], relevant, 5) == 0.0
