"""AUD-021: generation-based re-ingestion, live-generation retrieval, citation snapshots.

Database-free: the stores are generation-aware in-memory fakes and the
registry is an in-memory stand-in with the same contract as
``GenerationRegistry`` (its PostgreSQL behaviour is covered separately).
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterator
from itertools import count

import pytest

from app.core.exceptions import KnowledgeIngestionError
from app.llm.citation_snapshot import CitedPassage, snapshot_cited_passages
from app.rag.chunking import chunk_document
from app.rag.embeddings import HashEmbeddingService
from app.rag.generations import ActiveGenerationCache
from app.rag.hybrid import HybridRetriever
from app.rag.ids import content_sha256
from app.rag.ingestion import IngestionService
from app.rag.models import ActiveGeneration, DocumentChunk, RetrievalFilters, SourceDocument
from app.rag.retrievers import LexicalRetriever, SemanticRetriever
from app.services.document_revision_service import _structured_payload
from tests.rag_fakes import InMemoryLexicalIndex, InMemorySemanticIndex

# --- fakes -------------------------------------------------------------------------------


def _in_generation(chunk: DocumentChunk, filters: RetrievalFilters) -> bool:
    return not filters.index_generation or chunk.index_generation == filters.index_generation


class GenerationalSemanticIndex(InMemorySemanticIndex):
    """Stores one copy per (chunk, generation), like the Qdrant repository."""

    def __init__(self) -> None:
        super().__init__()
        self.fail_count_for: str | None = None

    def ensure_generation_mappings(self) -> None:
        return None

    def upsert(self, chunks: list[DocumentChunk], vectors: list[list[float]]) -> int:
        if self.fail_upsert:
            raise RuntimeError("qdrant down")
        for chunk, vector in zip(chunks, vectors, strict=True):
            self._points[f"{chunk.chunk_id}:{chunk.index_generation}"] = (chunk, vector)
        return len(chunks)

    def search(self, vector, *, top_k, filters):  # type: ignore[no-untyped-def]
        everything = super().search(vector, top_k=len(self._points) or 1, filters=filters)
        return [hit for hit in everything if _in_generation(hit.chunk, filters)][:top_k]

    def count_generation(self, generation: str) -> int:
        if generation == self.fail_count_for:
            return 0
        return sum(1 for chunk, _ in self._points.values() if chunk.index_generation == generation)

    def delete_generation(self, generation: str) -> int:
        return self._delete(lambda chunk: chunk.index_generation == generation)

    def delete_all_except_generation(self, generation: str) -> int:
        return self._delete(lambda chunk: chunk.index_generation != generation)

    def generation_hashes(self, generation: str) -> dict[str, str]:
        return {
            chunk.chunk_id: chunk.content_sha256
            for chunk, _ in self._points.values()
            if chunk.index_generation == generation
        }

    def generations(self) -> set[str]:
        return {chunk.index_generation for chunk, _ in self._points.values()}

    def _delete(self, predicate) -> int:  # type: ignore[no-untyped-def]
        doomed = [key for key, (chunk, _) in self._points.items() if predicate(chunk)]
        for key in doomed:
            del self._points[key]
        return len(doomed)


class GenerationalLexicalIndex(InMemoryLexicalIndex):
    """Stores one document per (chunk, generation), like the Elasticsearch repository."""

    def ensure_generation_mappings(self) -> None:
        return None

    def upsert(self, chunks: list[DocumentChunk]) -> int:
        if self.fail_upsert:
            raise RuntimeError("elasticsearch down")
        for chunk in chunks:
            self._docs[f"{chunk.chunk_id}:{chunk.index_generation}"] = chunk
        return len(chunks)

    def search(self, query, *, top_k, filters):  # type: ignore[no-untyped-def]
        everything = super().search(query, top_k=len(self._docs) or 1, filters=filters)
        return [hit for hit in everything if _in_generation(hit.chunk, filters)][:top_k]

    def count_generation(self, generation: str) -> int:
        return sum(1 for chunk in self._docs.values() if chunk.index_generation == generation)

    def delete_generation(self, generation: str) -> int:
        return self._delete(lambda chunk: chunk.index_generation == generation)

    def delete_all_except_generation(self, generation: str) -> int:
        return self._delete(lambda chunk: chunk.index_generation != generation)

    def generations(self) -> set[str]:
        return {chunk.index_generation for chunk in self._docs.values()}

    def _delete(self, predicate) -> int:  # type: ignore[no-untyped-def]
        doomed = [key for key, chunk in self._docs.items() if predicate(chunk)]
        for key in doomed:
            del self._docs[key]
        return len(doomed)


class InMemoryGenerationRegistry:
    """The ``GenerationRegistry`` contract without a database."""

    def __init__(self) -> None:
        self.status: dict[str, str] = {}
        self.models: dict[str, tuple[str, int]] = {}
        self._labels: Iterator[int] = count(1)

    def active(self) -> str | None:
        return next((label for label, state in self.status.items() if state == "active"), None)

    def active_generation(self) -> ActiveGeneration | None:
        label = self.active()
        if label is None:
            return None
        model, dimension = self.models[label]
        return ActiveGeneration(label, embedding_model=model, embedding_dimension=dimension)

    def begin(
        self,
        *,
        corpus_version: str,
        chunk_count: int,
        embedding_model: str,
        embedding_dimension: int,
    ) -> str:
        _ = corpus_version, chunk_count
        label = f"g{next(self._labels)}"
        self.status[label] = "building"
        self.models[label] = (embedding_model, embedding_dimension)
        return label

    def activate(self, generation: str) -> str | None:
        if self.status.get(generation) != "building":
            raise RuntimeError(f"Generation {generation} is not a build in progress.")
        previous = self.active()
        if previous is not None:
            self.status[previous] = "retired"
        self.status[generation] = "active"
        return previous

    def fail(self, generation: str) -> None:
        if self.status.get(generation) == "building":
            self.status[generation] = "failed"


def _document(document_id: str, text: str, *, version: str = "1.0") -> SourceDocument:
    return SourceDocument(
        document_id=document_id,
        title=document_id.replace("-", " ").title(),
        source="synthetic-hospital-knowledge",
        document_type="protocol",
        version=version,
        effective_date="2026-01-01",
        category="emergency",
        department="emergency",
        tags=("test",),
        text=text,
        relative_path=f"{document_id}.md",
    )


def _chunks(*documents: SourceDocument) -> list[DocumentChunk]:
    return [chunk for document in documents for chunk in chunk_document(document)]


@pytest.fixture
def stores() -> (
    tuple[GenerationalSemanticIndex, GenerationalLexicalIndex, InMemoryGenerationRegistry]
):
    return GenerationalSemanticIndex(), GenerationalLexicalIndex(), InMemoryGenerationRegistry()


def _service(stores, *, on_activated=None) -> IngestionService:  # type: ignore[no-untyped-def]
    semantic, lexical, registry = stores
    return IngestionService(
        semantic,
        lexical,
        HashEmbeddingService(),
        generations=registry,  # type: ignore[arg-type]
        on_activated=on_activated,
    )


SEPSIS = _document(
    "sepsis-bundle", "## Bundle\n\nGive fluids and take blood cultures within one hour.\n"
)
ISOLATION = _document("contact-isolation", "## PPE\n\nGown and gloves for contact isolation.\n")


# --- rebuild_generation ------------------------------------------------------------------


def test_a_rebuild_activates_the_new_generation_and_retires_the_old(stores) -> None:  # type: ignore[no-untyped-def]
    semantic, lexical, registry = stores
    activations: list[str] = []
    service = _service(stores, on_activated=lambda: activations.append("cache invalidated"))

    first = service.rebuild_generation(_chunks(SEPSIS, ISOLATION), document_count=2)
    second = service.rebuild_generation(_chunks(SEPSIS, ISOLATION), document_count=2)

    assert first.activated and second.activated
    assert first.success and second.success
    assert registry.status == {first.index_generation: "retired", second.index_generation: "active"}
    # Only the live generation remains in either store, complete.
    assert semantic.generations() == lexical.generations() == {second.index_generation}
    assert semantic.count() == lexical.count() == second.chunk_count
    assert second.retired_removed == first.chunk_count
    assert activations == ["cache invalidated", "cache invalidated"]


def test_a_failed_build_is_discarded_and_the_live_generation_keeps_serving(stores) -> None:  # type: ignore[no-untyped-def]
    semantic, lexical, registry = stores
    service = _service(stores)
    live = service.rebuild_generation(_chunks(SEPSIS), document_count=1)

    lexical.fail_upsert = True
    broken = service.rebuild_generation(_chunks(SEPSIS, ISOLATION), document_count=2)

    assert not broken.activated
    assert broken.errors and broken.errors[0].startswith("build failed")
    assert registry.status[broken.index_generation] == "failed"
    assert registry.active() == live.index_generation
    # The half-written Qdrant copy is gone; the live generation is untouched.
    assert semantic.generations() == lexical.generations() == {live.index_generation}
    assert semantic.count() == live.chunk_count


def test_a_build_missing_rows_in_one_store_is_never_activated(stores) -> None:  # type: ignore[no-untyped-def]
    semantic, _lexical, registry = stores
    service = _service(stores)
    live = service.rebuild_generation(_chunks(SEPSIS), document_count=1)
    semantic.fail_count_for = "g2"  # Qdrant "loses" the next generation's points.

    incomplete = service.rebuild_generation(_chunks(SEPSIS), document_count=1)

    assert not incomplete.activated
    assert not incomplete.qdrant_ok
    assert "verification failed" in incomplete.errors[0]
    assert registry.active() == live.index_generation
    assert registry.status["g2"] == "failed"


def test_text_edited_without_a_version_bump_is_reported(stores) -> None:  # type: ignore[no-untyped-def]
    service = _service(stores)
    service.rebuild_generation(_chunks(SEPSIS), document_count=1)
    edited = _document(
        "sepsis-bundle", "## Bundle\n\nGive fluids and take lactate within three hours.\n"
    )

    report = service.rebuild_generation(_chunks(edited), document_count=1)

    assert report.activated
    assert report.changed_without_version == tuple(sorted(c.chunk_id for c in _chunks(edited)))


def test_a_version_bump_is_not_reported_as_an_unversioned_edit(stores) -> None:  # type: ignore[no-untyped-def]
    service = _service(stores)
    service.rebuild_generation(_chunks(SEPSIS), document_count=1)
    bumped = _document(
        "sepsis-bundle", "## Bundle\n\nGive fluids within three hours.\n", version="2.0"
    )

    assert (
        service.rebuild_generation(_chunks(bumped), document_count=1).changed_without_version == ()
    )


def test_rebuilds_require_a_registry() -> None:
    service = IngestionService(
        GenerationalSemanticIndex(), GenerationalLexicalIndex(), HashEmbeddingService()
    )
    with pytest.raises(KnowledgeIngestionError):
        service.rebuild_generation(_chunks(SEPSIS), document_count=1)


# --- retrieval sees only the live generation ---------------------------------------------


def _retriever(stores, active) -> HybridRetriever:  # type: ignore[no-untyped-def]
    semantic, lexical, _registry = stores
    embeddings = HashEmbeddingService()
    retriever = HybridRetriever(
        SemanticRetriever(semantic, embeddings),
        LexicalRetriever(lexical),
        embedding_model=embeddings.model_name,
        embedding_dimension=embeddings.dimension,
        rrf_k=60,
        query_max_length=500,
        reranker=None,
        rerank_candidates=10,
        reranker_model=None,
    )
    retriever.follow_generation(active)
    return retriever


def test_retrieval_reads_only_the_active_generation(stores) -> None:  # type: ignore[no-untyped-def]
    semantic, lexical, registry = stores
    live = _service(stores).rebuild_generation(_chunks(SEPSIS), document_count=1)
    # A half-built generation sits beside the live one (as during a rebuild).
    building = registry.begin(
        corpus_version="x",
        chunk_count=1,
        embedding_model="hash-embedding-test",
        embedding_dimension=384,
    )
    stale = [dataclasses.replace(c, index_generation=building) for c in _chunks(SEPSIS)]
    semantic.upsert(stale, HashEmbeddingService().embed_documents([c.text for c in stale]))
    lexical.upsert(stale)

    result = _retriever(stores, registry.active_generation).retrieve(
        "blood cultures fluids", top_k=5
    )

    assert result.results
    assert {p.index_generation for p in result.results} == {live.index_generation}
    assert all(p.content_sha256 == content_sha256(p.text) for p in result.results)


def test_without_an_active_generation_retrieval_is_unfiltered(stores) -> None:  # type: ignore[no-untyped-def]
    semantic, lexical, _registry = stores
    legacy = _chunks(SEPSIS)  # indexed before generations existed
    semantic.upsert(legacy, HashEmbeddingService().embed_documents([c.text for c in legacy]))
    lexical.upsert(legacy)

    result = _retriever(stores, lambda: None).retrieve("blood cultures fluids", top_k=5)

    assert result.results


# --- ActiveGenerationCache ---------------------------------------------------------------


class _FlakyRegistry:
    def __init__(self) -> None:
        self.value: str | None = "g1"
        self.calls = 0
        self.down = False

    def active_generation(self) -> ActiveGeneration | None:
        self.calls += 1
        if self.down:
            raise ConnectionError("database unreachable")
        return ActiveGeneration(self.value, "hash-embedding-test", 384) if self.value else None


def test_the_cache_refreshes_after_its_ttl_and_on_invalidate() -> None:
    registry = _FlakyRegistry()
    cache = ActiveGenerationCache(registry, ttl_seconds=3600)  # type: ignore[arg-type]

    assert cache() == "g1"
    registry.value = "g2"
    assert cache() == "g1"  # still fresh
    assert registry.calls == 1
    cache.invalidate()
    assert cache() == "g2"
    assert registry.calls == 2


def test_the_cache_keeps_the_last_known_generation_when_the_database_blips() -> None:
    registry = _FlakyRegistry()
    cache = ActiveGenerationCache(registry, ttl_seconds=0)  # type: ignore[arg-type]
    assert cache() == "g1"

    registry.down = True

    # Never widens retrieval to every generation because of an outage.
    assert cache() == "g1"


# --- citation snapshots ------------------------------------------------------------------


def _passage(chunk_id: str, text: str, **extra: str) -> dict[str, str]:
    return {
        "chunk_id": chunk_id,
        "document_id": "sepsis-bundle",
        "title": "Sepsis Bundle",
        "section": "Bundle",
        "version": "1.0",
        "source_reference": "sepsis-bundle.md#bundle",
        "text": text,
        **extra,
    }


def test_snapshots_keep_cited_passages_in_citation_order_once_each() -> None:
    knowledge = {
        "passages": [
            _passage("a", "first text", content_sha256="h-a", index_generation="g7"),
            _passage("b", "second text"),
        ]
    }

    snapshot = snapshot_cited_passages(["b", "a", "b", "not-retrieved"], knowledge)

    assert [item["chunk_id"] for item in snapshot] == ["b", "a"]
    assert snapshot[1]["content_sha256"] == "h-a"
    assert snapshot[1]["index_generation"] == "g7"
    # Pre-generation chunks carry no stored hash: it is computed from the cited text.
    assert snapshot[0]["content_sha256"] == content_sha256("second text")
    # Provenance only: source text never enters a stored draft.
    assert "text" not in snapshot[0]
    assert "second text" not in repr(snapshot)


def test_no_knowledge_means_no_snapshot() -> None:
    assert snapshot_cited_passages(["a"], None) == []
    assert snapshot_cited_passages(["a"], {"passages": []}) == []


def test_revisions_store_the_snapshot_with_the_draft() -> None:
    cited = CitedPassage.from_passage(_passage("a", "first text")).as_dict()

    payload = _structured_payload({"sections": [], "cited_passages": [cited]})

    assert payload["cited_passages"] == [cited]
    assert _structured_payload({})["cited_passages"] == []
