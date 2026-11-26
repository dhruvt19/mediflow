"""Stage 3 S03.03/S03.04: knowledge-generation lifecycle under failure.

Provider-free: in-memory indexes with injected faults and the in-memory
registry, which implements the same state machine as the PostgreSQL one.
``SimulatedCrash`` derives from ``BaseException`` so, like a killed process,
it skips every ``except Exception`` cleanup path.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from app.core.exceptions import (
    KnowledgeBackendUnavailableError,
    KnowledgeEmbeddingError,
    KnowledgeGenerationNotFoundError,
    KnowledgeNotInitializedError,
    KnowledgePublicationConflictError,
    KnowledgeSnapshotInvalidError,
)
from app.models.enums import KnowledgeGenerationState as State
from app.rag.embeddings import HashEmbeddingService
from app.rag.generations import InMemoryGenerationRegistry
from app.rag.hybrid import HybridRetriever
from app.rag.ingestion import GenerationRetention, IngestionService
from app.rag.models import SourceDocument
from app.rag.retrievers import LexicalRetriever, SemanticRetriever
from tests.rag_fakes import InMemoryLexicalIndex, InMemorySemanticIndex


class SimulatedCrash(BaseException):
    """A process death: no ``except Exception`` handler runs."""


class CountingEmbeddings(HashEmbeddingService):
    def __init__(self) -> None:
        super().__init__()
        self.calls = 0
        self.wrong_dimension = False

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self.calls += 1
        vectors = super().embed_documents(texts)
        return [vector[:-1] for vector in vectors] if self.wrong_dimension else vectors


def _doc(document_id: str, text: str, *, version: str = "1.0") -> SourceDocument:
    return SourceDocument(
        document_id=document_id,
        title=document_id.replace("-", " ").title(),
        source="synthetic-hospital-knowledge",
        document_type="protocol",
        version=version,
        effective_date="2026-01-01",
        category="infection-control",
        department="infection-control",
        tags=("test",),
        text=f"## Section\n\n{text}\n",
        relative_path=f"{document_id}.md",
    )


ISOLATION = _doc("contact-isolation", "Gown and gloves for contact isolation.")
ISOLATION_V2 = _doc("contact-isolation", "Revised gown guidance for isolation.", version="2.0")
HYGIENE = _doc("hand-hygiene", "Soap and water hand hygiene after care.")


class Stack:
    def __init__(self, retention: GenerationRetention | None = None) -> None:
        self.semantic = InMemorySemanticIndex()
        self.lexical = InMemoryLexicalIndex()
        self.embeddings = CountingEmbeddings()
        self.registry = InMemoryGenerationRegistry()
        self.service = IngestionService(
            self.semantic,
            self.lexical,
            self.embeddings,
            generations=self.registry,
            retention=retention or GenerationRetention(),
        )
        self.retriever = HybridRetriever(
            SemanticRetriever(self.semantic, HashEmbeddingService()),
            LexicalRetriever(self.lexical),
            generations=self.registry,
            embedding_model="hash-embedding-test",
            embedding_dimension=384,
            rrf_k=60,
            query_max_length=500,
        )

    def visible_documents(self) -> dict[str, set[tuple[str, str]]]:
        visible: dict[str, set[tuple[str, str]]] = {}
        for strategy in ("semantic", "lexical"):
            result = self.retriever.retrieve(
                "gown gloves isolation soap water hygiene care guidance revised",
                top_k=20,
                strategy=strategy,
            )
            visible[strategy] = {(item.document_id, item.version) for item in result.results}
        return visible

    def state(self, generation_id: str | None) -> State:
        assert generation_id is not None
        record = self.registry.get(generation_id)
        assert record is not None
        return record.state

    def records_of(self, generation_id: str | None) -> int:
        return len(self.semantic.chunks_in(generation_id)) + len(
            self.lexical.chunks_in(generation_id)
        )


def _published(stack: Stack, *documents: SourceDocument) -> str:
    report = stack.service.ingest_documents(list(documents))
    assert report.outcome == "published", report.errors
    assert report.generation_id is not None
    return report.generation_id


BOTH = {"semantic", "lexical"}


def _expect(stack: Stack, *pairs: tuple[str, str]) -> None:
    visible = stack.visible_documents()
    assert set(visible) == BOTH
    for strategy in BOTH:
        assert visible[strategy] == set(pairs), strategy


# --- update, delete, supersede ---------------------------------------------


def test_update_supersedes_version_and_removal_drops_document() -> None:
    stack = Stack()
    first = _published(stack, ISOLATION, HYGIENE)
    _expect(stack, ("contact-isolation", "1.0"), ("hand-hygiene", "1.0"))

    second = _published(stack, ISOLATION_V2, HYGIENE)
    _expect(stack, ("contact-isolation", "2.0"), ("hand-hygiene", "1.0"))
    assert stack.state(first) is State.RETIRED

    _published(stack, ISOLATION_V2)
    _expect(stack, ("contact-isolation", "2.0"))
    assert stack.state(second) is State.RETIRED


def test_retired_generation_survives_reader_grace_then_is_purged() -> None:
    stack = Stack(GenerationRetention(keep_retired=0, retired_grace=timedelta(minutes=15)))
    first = _published(stack, ISOLATION)
    _published(stack, ISOLATION_V2)

    # Within the grace period a reader that captured ``first`` still finds its data.
    assert stack.records_of(first) > 0
    stack.service.collect_garbage()
    assert stack.state(first) is State.RETIRED
    assert stack.records_of(first) > 0

    stack.registry.advance_clock_for_tests(timedelta(minutes=16))
    report = stack.service.collect_garbage()
    assert report.purged == [first]
    assert stack.state(first) is State.PURGED
    assert stack.records_of(first) == 0
    _expect(stack, ("contact-isolation", "2.0"))


def test_latest_retired_generation_is_kept_for_rollback() -> None:
    stack = Stack()  # keep_retired=1
    first = _published(stack, ISOLATION)
    second = _published(stack, ISOLATION_V2)
    stack.registry.advance_clock_for_tests(timedelta(days=1))
    stack.service.collect_garbage()
    assert stack.state(first) is State.RETIRED and stack.records_of(first) > 0

    stack.service.rollback(first)
    _expect(stack, ("contact-isolation", "1.0"))
    assert stack.state(second) is State.RETIRED


def test_rollback_refuses_incomplete_or_unknown_generation() -> None:
    stack = Stack()
    first = _published(stack, ISOLATION)
    _published(stack, ISOLATION_V2)
    stack.lexical.delete_generation(first)  # retired data damaged out of band
    with pytest.raises(KnowledgeGenerationNotFoundError):
        stack.service.rollback(first)
    with pytest.raises(KnowledgeGenerationNotFoundError):
        stack.service.rollback("00000000-0000-0000-0000-000000000000")
    _expect(stack, ("contact-isolation", "2.0"))


# --- failures before and during staging -------------------------------------


def test_identical_replay_writes_and_embeds_nothing() -> None:
    stack = Stack()
    first = _published(stack, ISOLATION, HYGIENE)
    calls = stack.embeddings.calls
    report = stack.service.ingest_documents([ISOLATION, HYGIENE])
    assert report.outcome == "unchanged" and report.generation_id == first
    assert stack.embeddings.calls == calls
    assert len(stack.registry.history()) == 1


def test_ambiguous_snapshot_is_rejected_before_any_write() -> None:
    stack = Stack()
    first = _published(stack, ISOLATION)
    with pytest.raises(KnowledgeSnapshotInvalidError):
        stack.service.ingest_documents([ISOLATION, ISOLATION_V2])
    with pytest.raises(KnowledgeSnapshotInvalidError):
        stack.service.ingest_documents([])
    assert [record.id for record in stack.registry.history()] == [first]
    _expect(stack, ("contact-isolation", "1.0"))


def test_wrong_embedding_dimension_stages_nothing() -> None:
    stack = Stack()
    _published(stack, ISOLATION)
    stack.embeddings.wrong_dimension = True
    with pytest.raises(KnowledgeEmbeddingError):
        stack.service.ingest_documents([ISOLATION_V2])
    assert len(stack.registry.history()) == 1
    _expect(stack, ("contact-isolation", "1.0"))


@pytest.mark.parametrize(
    "fault",
    [
        "semantic_down",
        "lexical_down",
        "lexical_timeout",
        "lost_write",
        "corrupted_write",
        "readback_down",
    ],
)
def test_partial_failure_abandons_staged_generation_and_keeps_active(fault: str) -> None:
    stack = Stack()
    _published(stack, ISOLATION)

    if fault == "semantic_down":
        stack.semantic.fail_upsert = True
    elif fault == "lexical_down":
        stack.lexical.fail_upsert = True
    elif fault == "lexical_timeout":

        def timeout() -> None:
            # The real adapters translate SDK/network timeouts into this error.
            raise KnowledgeBackendUnavailableError("write timed out")

        stack.lexical.before_upsert = timeout
    elif fault == "lost_write":
        stack.lexical.drop_on_upsert = 1
    elif fault == "corrupted_write":
        stack.semantic.corrupt_on_upsert = True
    else:
        stack.semantic.fail_manifest = True

    report = stack.service.ingest_documents([ISOLATION_V2])

    assert report.outcome == "failed" and not report.success
    if fault == "readback_down":
        # A purge is only recorded once read-back proves it; GC retries later.
        assert stack.state(report.generation_id) is State.ABANDONED
        stack.semantic.fail_manifest = False
        assert report.generation_id in stack.service.collect_garbage().purged
    assert stack.state(report.generation_id) is State.PURGED
    assert stack.records_of(report.generation_id) == 0
    _expect(stack, ("contact-isolation", "1.0"))


def test_unexpected_error_abandons_staged_generation_and_reraises() -> None:
    stack = Stack()
    _published(stack, ISOLATION)

    def bug() -> None:
        raise ZeroDivisionError("defect in a write path")

    stack.lexical.before_upsert = bug
    with pytest.raises(ZeroDivisionError):
        stack.service.ingest_documents([ISOLATION_V2])
    staged = stack.registry.history()[0]
    assert staged.state is State.PURGED and staged.failure_reason == "unexpected_error"
    assert stack.records_of(staged.id) == 0
    _expect(stack, ("contact-isolation", "1.0"))


def test_failed_purge_after_abandon_is_retried_by_garbage_collection() -> None:
    stack = Stack()
    _published(stack, ISOLATION)
    stack.lexical.fail_upsert = True
    stack.semantic.fail_delete = True
    report = stack.service.ingest_documents([ISOLATION_V2])
    assert report.outcome == "failed"
    assert stack.state(report.generation_id) is State.ABANDONED
    assert stack.records_of(report.generation_id) > 0  # semantic write landed

    stack.semantic.fail_delete = False
    stack.lexical.fail_upsert = False
    gc = stack.service.collect_garbage()
    assert report.generation_id in gc.purged
    assert stack.records_of(report.generation_id) == 0
    _expect(stack, ("contact-isolation", "1.0"))


# --- crash recovery ----------------------------------------------------------


def test_crash_mid_staging_leaves_active_intact_and_gc_recovers() -> None:
    stack = Stack()
    first = _published(stack, ISOLATION)

    def crash() -> None:
        raise SimulatedCrash

    stack.lexical.before_upsert = crash
    with pytest.raises(SimulatedCrash):
        stack.service.ingest_documents([ISOLATION_V2])

    staged = next(record for record in stack.registry.history() if record.id != first)
    assert staged.state is State.STAGING
    assert stack.records_of(staged.id) > 0  # the semantic write landed
    _expect(stack, ("contact-isolation", "1.0"))

    # A fresh process before the stale window must not touch an in-flight run.
    assert stack.service.collect_garbage().abandoned == []
    stack.registry.advance_clock_for_tests(timedelta(hours=2))
    gc = stack.service.collect_garbage()
    assert gc.abandoned == [staged.id] and staged.id in gc.purged
    assert stack.records_of(staged.id) == 0
    _expect(stack, ("contact-isolation", "1.0"))


def test_crash_after_publication_before_cleanup_converges() -> None:
    stack = Stack(GenerationRetention(keep_retired=0, retired_grace=timedelta(0)))
    first = _published(stack, ISOLATION)
    original = stack.service.collect_garbage

    def crash(**_kwargs: object) -> None:
        raise SimulatedCrash

    stack.service.collect_garbage = crash  # type: ignore[method-assign]
    with pytest.raises(SimulatedCrash):
        stack.service.ingest_documents([ISOLATION_V2])
    _expect(stack, ("contact-isolation", "2.0"))  # publication committed
    assert stack.records_of(first) > 0

    stack.service.collect_garbage = original  # type: ignore[method-assign]
    assert first in stack.service.collect_garbage().purged
    assert stack.records_of(first) == 0


# --- concurrency and reader isolation ----------------------------------------


def test_concurrent_publishers_from_same_base_one_wins() -> None:
    stack = Stack()
    base = _published(stack, ISOLATION)
    winner: dict[str, str] = {}

    def publish_competitor() -> None:
        winner["id"] = _published(stack, ISOLATION, HYGIENE)

    stack.semantic.before_upsert = publish_competitor
    with pytest.raises(KnowledgePublicationConflictError):
        stack.service.ingest_documents([ISOLATION_V2])

    loser = next(r for r in stack.registry.history() if r.id not in {base, winner["id"]})
    assert loser.state is State.PURGED and loser.failure_reason == "publish_conflict"
    assert stack.records_of(loser.id) == 0
    _expect(stack, ("contact-isolation", "1.0"), ("hand-hygiene", "1.0"))


def test_request_reads_one_generation_even_if_publish_happens_midway() -> None:
    stack = Stack()
    _published(stack, ISOLATION)
    original_search = stack.semantic.search
    fired: list[bool] = []

    def search_then_publish(*args: object, **kwargs: object):  # noqa: ANN202
        hits = original_search(*args, **kwargs)  # type: ignore[arg-type]
        if not fired:
            fired.append(True)
            _published(stack, ISOLATION_V2)  # lands between the two backend reads
        return hits

    stack.semantic.search = search_then_publish  # type: ignore[method-assign]
    result = stack.retriever.retrieve("gown gloves isolation guidance revised", top_k=10)
    assert fired
    assert {item.version for item in result.results} == {"1.0"}
    assert all(
        item.semantic_rank is not None or item.lexical_rank is not None for item in result.results
    )
    _expect(stack, ("contact-isolation", "2.0"))


# --- pre-Stage-3 data ---------------------------------------------------------


def test_unversioned_legacy_records_are_never_visible_and_purged_explicitly() -> None:
    stack = Stack()
    from app.rag.chunking import chunk_document

    legacy = chunk_document(HYGIENE)
    stack.semantic.seed_unversioned(
        legacy, HashEmbeddingService().embed_documents([chunk.text for chunk in legacy])
    )
    stack.lexical.seed_unversioned(legacy)
    with pytest.raises(KnowledgeNotInitializedError):
        stack.visible_documents()
    with pytest.raises(KnowledgeNotInitializedError):
        stack.service.collect_garbage(purge_unversioned=True)

    _published(stack, ISOLATION)
    _expect(stack, ("contact-isolation", "1.0"))  # legacy hand-hygiene stays invisible
    assert stack.service.collect_garbage(purge_unversioned=True).unversioned_purged
    assert None not in stack.semantic.generations() | stack.lexical.generations()
