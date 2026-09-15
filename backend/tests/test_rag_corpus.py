"""Corpus governance: size, provenance, and no PHI."""

from __future__ import annotations

import re
from pathlib import Path

from app.rag.chunking import chunk_document
from app.rag.parsing import default_corpus_root, load_corpus

_PHI_PATTERNS = [
    re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),  # SSN-like
    re.compile(r"\bMRN\b", re.IGNORECASE),
    re.compile(r"@mediflow\.example\.com"),
    re.compile(r"\bpatient_id\b", re.IGNORECASE),
]


def test_corpus_is_synthetic_and_diverse() -> None:
    documents = load_corpus(default_corpus_root())
    assert 15 <= len(documents) <= 25
    types = {document.document_type for document in documents}
    categories = {document.category for document in documents}
    assert "protocol" in types
    assert "sop" in types
    assert "policy" in types
    assert len(categories) >= 5
    for document in documents:
        assert document.source == "synthetic-hospital-knowledge"
        assert document.version
        assert document.effective_date
        chunks = chunk_document(document)
        assert chunks
        for chunk in chunks:
            assert chunk.document_id == document.document_id
            assert chunk.version == document.version
            assert chunk.source_reference


def test_corpus_contains_no_phi_markers() -> None:
    root = default_corpus_root()
    for path in Path(root).glob("*.md"):
        text = path.read_text(encoding="utf-8")
        for pattern in _PHI_PATTERNS:
            assert pattern.search(text) is None, f"{path.name} matched {pattern.pattern}"
