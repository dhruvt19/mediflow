"""AUD-051 (AI-21): model revisions are pinned and every generation records its model.

Retrieval refuses a live generation written by another embedding model, even
one of the same dimension; a legacy generation (no recorded model) is served
with a single warning. Database-free: fakes stand in for PostgreSQL and the
vector stores (the registry's PostgreSQL behaviour is in the ``_db`` tests).
"""

from __future__ import annotations

import logging
import sys
import types

import pytest

from app.core.exceptions import KnowledgeNotInitializedError
from app.rag.embeddings import HashEmbeddingService, SentenceTransformerEmbeddingService
from app.rag.errors import KnowledgeEmbeddingModelMismatchError
from app.rag.generations import ActiveGenerationCache
from app.rag.hybrid import HybridRetriever
from app.rag.ingestion import IngestionService
from app.rag.models import ActiveGeneration
from app.rag.reranker import CrossEncoderReranker
from app.rag.retrievers import LexicalRetriever, SemanticRetriever
from tests.test_knowledge_generations import (
    SEPSIS,
    GenerationalLexicalIndex,
    GenerationalSemanticIndex,
    InMemoryGenerationRegistry,
    _chunks,
)

LOCKED_EMBEDDING_REVISION = "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"
LOCKED_RERANKER_REVISION = "233902d25c440f23af6f7d6e94d2946bac0bee0a"


def _retriever(
    semantic: GenerationalSemanticIndex,
    lexical: GenerationalLexicalIndex,
    embeddings: HashEmbeddingService,
    source,  # type: ignore[no-untyped-def]
) -> HybridRetriever:
    retriever = HybridRetriever(
        SemanticRetriever(semantic, embeddings),
        LexicalRetriever(lexical),
        embedding_model=embeddings.model_name,
        embedding_dimension=embeddings.dimension,
        rrf_k=60,
        query_max_length=500,
    )
    retriever.follow_generation(source)
    return retriever


@pytest.fixture
def built() -> (
    tuple[GenerationalSemanticIndex, GenerationalLexicalIndex, InMemoryGenerationRegistry]
):
    semantic, lexical, registry = (
        GenerationalSemanticIndex(),
        GenerationalLexicalIndex(),
        InMemoryGenerationRegistry(),
    )
    IngestionService(
        semantic, lexical, HashEmbeddingService(model_name="model-a"), generations=registry
    ).rebuild_generation(_chunks(SEPSIS), document_count=1)
    return semantic, lexical, registry


# --- recording ------------------------------------------------------------------------


def test_a_rebuild_records_the_ingesting_model_and_dimension(built) -> None:  # type: ignore[no-untyped-def]
    _semantic, _lexical, registry = built

    live = registry.active_generation()

    assert live is not None
    assert (live.embedding_model, live.embedding_dimension) == ("model-a", 384)


# --- the retrieval check ----------------------------------------------------------------


def test_the_same_model_retrieves(built) -> None:  # type: ignore[no-untyped-def]
    semantic, lexical, registry = built
    embeddings = HashEmbeddingService(model_name="model-a")

    result = _retriever(semantic, lexical, embeddings, registry.active_generation).retrieve(
        "blood cultures fluids", top_k=3
    )

    assert result.results


@pytest.mark.parametrize("strategy", ["hybrid", "semantic", "lexical"])
def test_another_model_of_the_same_dimension_is_refused(built, strategy) -> None:  # type: ignore[no-untyped-def]
    semantic, lexical, registry = built
    other = HashEmbeddingService(model_name="model-b")  # also 384-dimensional

    retriever = _retriever(semantic, lexical, other, registry.active_generation)
    with pytest.raises(KnowledgeEmbeddingModelMismatchError) as refused:
        retriever.retrieve("blood cultures fluids", top_k=3, strategy=strategy)

    # Handled everywhere a "not initialized" knowledge base already is: a 503.
    assert isinstance(refused.value, KnowledgeNotInitializedError)
    assert refused.value.status_code == 503
    assert refused.value.error_code == "knowledge_embedding_model_mismatch"


def test_a_recorded_dimension_that_differs_is_refused(built) -> None:  # type: ignore[no-untyped-def]
    semantic, lexical, _registry = built
    embeddings = HashEmbeddingService(model_name="model-a")
    live = ActiveGeneration("g1", embedding_model="model-a", embedding_dimension=768)

    with pytest.raises(KnowledgeEmbeddingModelMismatchError):
        _retriever(semantic, lexical, embeddings, lambda: live).retrieve("fluids", top_k=3)


def test_a_legacy_generation_is_served_with_one_warning(built, caplog) -> None:  # type: ignore[no-untyped-def]
    semantic, lexical, registry = built
    label = registry.active()
    assert label is not None
    legacy = ActiveGeneration(label)  # built before models were recorded
    retriever = _retriever(
        semantic, lexical, HashEmbeddingService(model_name="model-b"), lambda: legacy
    )

    with caplog.at_level(logging.WARNING, logger="app.rag.hybrid"):
        first = retriever.retrieve("blood cultures fluids", top_k=3)
        retriever.retrieve("blood cultures fluids", top_k=3)

    assert first.results
    warnings = [
        r for r in caplog.records if r.__dict__.get("event") == "rag.generation.model_unrecorded"
    ]
    assert len(warnings) == 1


def test_without_a_live_generation_nothing_is_checked(built) -> None:  # type: ignore[no-untyped-def]
    semantic, lexical, _registry = built
    retriever = _retriever(
        semantic, lexical, HashEmbeddingService(model_name="other"), lambda: None
    )

    assert retriever.retrieve("blood cultures fluids", top_k=3).results


def test_the_cache_carries_the_identity_and_keeps_it_through_a_blip() -> None:
    class Registry:
        down = False

        def active_generation(self) -> ActiveGeneration | None:
            if self.down:
                raise ConnectionError("database unreachable")
            return ActiveGeneration("g7", "model-a", 384)

    registry = Registry()
    cache = ActiveGenerationCache(registry, ttl_seconds=0)

    assert cache.current() == ActiveGeneration("g7", "model-a", 384)
    registry.down = True
    assert cache.current() == ActiveGeneration("g7", "model-a", 384)
    assert cache() == "g7"


# --- revision pinning ---------------------------------------------------------------------


def _fake_sentence_transformers(monkeypatch, **classes: type) -> None:  # type: ignore[no-untyped-def]
    """Stand in for the library (importing it loads torch) to capture constructor calls."""

    module = types.ModuleType("sentence_transformers")
    for name, cls in classes.items():
        setattr(module, name, cls)
    monkeypatch.setitem(sys.modules, "sentence_transformers", module)


def test_the_embedding_model_is_loaded_at_the_pinned_revision(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    calls: list[tuple[str, dict[str, object]]] = []

    class FakeSentenceTransformer:
        def __init__(self, name: str, **kwargs: object) -> None:
            calls.append((name, kwargs))

    _fake_sentence_transformers(monkeypatch, SentenceTransformer=FakeSentenceTransformer)
    service = SentenceTransformerEmbeddingService(
        "BAAI/bge-small-en-v1.5",
        dimension=384,
        revision=LOCKED_EMBEDDING_REVISION,
        local_files_only=True,
    )

    service.load()
    service.load()  # loaded once

    assert calls == [
        (
            "BAAI/bge-small-en-v1.5",
            {"revision": LOCKED_EMBEDDING_REVISION, "local_files_only": True},
        )
    ]


def test_the_reranker_is_loaded_at_the_pinned_revision(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    calls: list[tuple[str, dict[str, object]]] = []

    class FakeCrossEncoder:
        def __init__(self, name: str, **kwargs: object) -> None:
            calls.append((name, kwargs))

    _fake_sentence_transformers(monkeypatch, CrossEncoder=FakeCrossEncoder)
    CrossEncoderReranker(
        "cross-encoder/ms-marco-MiniLM-L-6-v2",
        revision=LOCKED_RERANKER_REVISION,
        local_files_only=True,
    ).load()

    assert calls == [
        (
            "cross-encoder/ms-marco-MiniLM-L-6-v2",
            {"max_length": 512, "revision": LOCKED_RERANKER_REVISION, "local_files_only": True},
        )
    ]


def test_the_runtime_passes_the_configured_revisions(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from app.core.config import Settings
    from app.rag import runtime

    settings = Settings(
        _env_file=None,
        app_env="test",
        embedding_model_revision=LOCKED_EMBEDDING_REVISION,
        reranker_model_revision=LOCKED_RERANKER_REVISION,
        rag_models_local_files_only=True,
    )

    models = runtime.create_model_clients(settings)
    embeddings, reranker = models.embeddings, models.reranker

    assert models.model_server is None
    assert isinstance(embeddings, SentenceTransformerEmbeddingService)
    assert isinstance(reranker, CrossEncoderReranker)
    assert embeddings.revision == LOCKED_EMBEDDING_REVISION
    assert reranker.revision == LOCKED_RERANKER_REVISION
    assert embeddings._local_files_only is True  # noqa: SLF001
