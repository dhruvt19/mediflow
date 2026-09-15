"""Golden dataset integrity — labels must point at real corpus chunks."""

from __future__ import annotations

import json
from pathlib import Path

from app.rag.chunking import chunk_document
from app.rag.parsing import default_corpus_root, load_corpus

_GOLDEN = Path(__file__).resolve().parents[1] / "data" / "knowledge" / "golden" / "dataset.json"


def test_golden_chunk_ids_exist_in_corpus() -> None:
    dataset = json.loads(_GOLDEN.read_text(encoding="utf-8"))
    documents = load_corpus(default_corpus_root())
    chunks = {chunk.chunk_id: chunk for document in documents for chunk in chunk_document(document)}
    assert dataset["queries"]
    for item in dataset["queries"]:
        assert item["query"].strip()
        assert item["expected_chunk_ids"]
        assert item["relevant_document_ids"]
        assert item["reasoning"]
        for chunk_id in item["expected_chunk_ids"]:
            assert chunk_id in chunks, f"{item['query_id']} unknown chunk {chunk_id}"
            assert chunks[chunk_id].document_id in item["relevant_document_ids"]
