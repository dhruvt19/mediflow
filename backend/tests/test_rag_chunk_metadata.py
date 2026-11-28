"""AUD-051 (AI-20): merged chunks keep every section label; the reranker sees whole chunks."""

from __future__ import annotations

from app.rag.chunking import MAX_CHARS, SECTION_SEPARATOR, chunk_document
from app.rag.models import SourceDocument
from app.rag.parsing import default_corpus_root, load_corpus
from app.rag.reranker import DEFAULT_PASSAGE_CHARS, CrossEncoderReranker


def _document(text: str) -> SourceDocument:
    return SourceDocument(
        document_id="falls-sop",
        title="Falls Prevention SOP",
        source="synthetic-hospital-knowledge",
        document_type="sop",
        version="1.0",
        effective_date="2026-01-01",
        category="nursing",
        department="nursing",
        tags=("falls",),
        text=text,
        relative_path="falls.md",
    )


def test_a_merged_chunk_lists_every_section_it_spans_in_order() -> None:
    text = (
        "## Purpose\n\nReduce inpatient falls.\n\n"
        "## Scope\n\nAll adult wards.\n\n"
        "## Procedure\n\nAssess fall risk on admission and after every transfer.\n"
    )

    chunks = chunk_document(_document(text))

    assert len(chunks) == 1  # three tiny sections fold into one chunk
    assert chunks[0].section == "Purpose; Scope; Procedure"
    assert chunks[0].section.split(SECTION_SEPARATOR) == ["Purpose", "Scope", "Procedure"]


def test_a_section_label_is_not_repeated_when_one_section_spans_merged_chunks() -> None:
    body = " ".join(["Gown and gloves for every room entry."] * 60)  # ~2.3k chars, one section
    text = f"## PPE\n\n{body}\n\nRemove PPE at the door.\n\n## Cleaning\n\nSporicidal wipes.\n"

    sections = [chunk.section for chunk in chunk_document(_document(text))]

    for label in sections:
        parts = label.split(SECTION_SEPARATOR)
        assert len(parts) == len(set(parts)), label


def test_every_corpus_label_names_headings_present_in_its_chunk() -> None:
    for document in load_corpus(default_corpus_root()):
        for chunk in chunk_document(document):
            for label in chunk.section.split(SECTION_SEPARATOR):
                assert f"## {label}" in chunk.text, (chunk.chunk_id, label)


def test_chunks_respect_the_size_budget_the_reranker_relies_on() -> None:
    for document in load_corpus(default_corpus_root()):
        assert all(len(chunk.text) <= MAX_CHARS for chunk in chunk_document(document))


class _RecordingCrossEncoder:
    def __init__(self) -> None:
        self.pairs: list[tuple[str, str]] = []

    def predict(self, pairs, **kwargs):  # type: ignore[no-untyped-def]
        self.pairs.extend(pairs)
        return [0.0 for _ in pairs]


def test_the_reranker_cap_is_the_largest_chunk() -> None:
    assert DEFAULT_PASSAGE_CHARS == MAX_CHARS
    reranker = CrossEncoderReranker("fake")
    model = _RecordingCrossEncoder()
    reranker._model = model  # noqa: SLF001 - inject the fake instead of loading a model
    longest = "x" * MAX_CHARS

    reranker.rerank("query", [longest, "y" * (MAX_CHARS + 50)], top_n=2)

    # A full-size chunk reaches the model untruncated (its tokenizer applies the
    # 512-token limit); only text beyond the chunker's maximum is cut.
    assert [len(passage) for _query, passage in model.pairs] == [MAX_CHARS, MAX_CHARS]
