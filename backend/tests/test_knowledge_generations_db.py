"""AUD-021: the generation registry on real PostgreSQL.

These rows must really commit (the registry opens its own short
transactions), so the tests use ``raw_session_factory`` and clear the table
around each test. Nothing else in the suite writes this table.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any

import pytest
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.knowledge_index_generation import GenerationStatus, KnowledgeIndexGeneration
from app.rag.generations import ActiveGeneration, ActiveGenerationCache, GenerationRegistry


@pytest.fixture
def registry(raw_session_factory: Callable[[], Session]) -> Iterator[GenerationRegistry]:
    def clear() -> None:
        with raw_session_factory() as session:
            session.execute(delete(KnowledgeIndexGeneration))
            session.commit()

    clear()
    yield GenerationRegistry(raw_session_factory)
    clear()


def _build(chunk_count: int) -> dict[str, Any]:
    """``begin`` arguments: every build records the model that writes it (AUD-051)."""

    return {
        "corpus_version": "v1",
        "chunk_count": chunk_count,
        "embedding_model": "BAAI/bge-small-en-v1.5",
        "embedding_dimension": 384,
    }


def _statuses(session: Session) -> dict[str, GenerationStatus]:
    rows = session.execute(
        select(KnowledgeIndexGeneration.generation, KnowledgeIndexGeneration.status)
    ).all()
    return dict(rows)


def test_activation_switches_the_live_generation_in_one_transaction(
    registry: GenerationRegistry, raw_session_factory: Callable[[], Session]
) -> None:
    first = registry.begin(**_build(3))
    assert registry.active() is None

    assert registry.activate(first) is None
    second = registry.begin(**_build(4))
    assert registry.active() == first  # a build in progress is never live

    assert registry.activate(second) == first
    assert registry.active() == second
    with raw_session_factory() as session:
        assert _statuses(session) == {
            first: GenerationStatus.RETIRED,
            second: GenerationStatus.ACTIVE,
        }
        retired = session.scalar(
            select(KnowledgeIndexGeneration).where(KnowledgeIndexGeneration.generation == first)
        )
        assert retired is not None
        assert retired.activated_at is not None
        assert retired.retired_at is not None


def test_only_a_build_in_progress_can_be_activated(
    registry: GenerationRegistry, raw_session_factory: Callable[[], Session]
) -> None:
    live = registry.begin(**_build(1))
    registry.activate(live)
    failed = registry.begin(**_build(1))
    registry.fail(failed)

    with pytest.raises(RuntimeError, match="not a build in progress"):
        registry.activate(failed)
    with pytest.raises(RuntimeError, match="not a build in progress"):
        registry.activate("g-never-registered")

    # The rejected switch rolled back: the live generation is still live.
    assert registry.active() == live
    with raw_session_factory() as session:
        assert _statuses(session)[failed] == GenerationStatus.FAILED


def test_failing_never_touches_the_live_generation(registry: GenerationRegistry) -> None:
    live = registry.begin(**_build(1))
    registry.activate(live)

    registry.fail(live)

    assert registry.active() == live


def test_the_database_allows_only_one_active_generation(
    registry: GenerationRegistry, raw_session_factory: Callable[[], Session]
) -> None:
    registry.activate(registry.begin(**_build(1)))

    with raw_session_factory() as session:
        session.add(
            KnowledgeIndexGeneration(
                generation="g-rogue",
                status=GenerationStatus.ACTIVE,
                corpus_version="v1",
                chunk_count=1,
            )
        )
        with pytest.raises(IntegrityError, match="uq_knowledge_index_generations_single_active"):
            session.commit()
        session.rollback()


def test_the_cache_reads_the_registry(registry: GenerationRegistry) -> None:
    cache = ActiveGenerationCache(registry, ttl_seconds=3600)
    assert cache() is None

    live = registry.begin(**_build(1))
    registry.activate(live)
    cache.invalidate()

    assert cache() == live


# --- AUD-051 (AI-21): the embedding model of each generation ----------------------------


def test_a_build_records_its_embedding_model_and_dimension(
    registry: GenerationRegistry, raw_session_factory: Callable[[], Session]
) -> None:
    live = registry.begin(**_build(2))
    registry.activate(live)

    assert registry.active_generation() == ActiveGeneration(live, "BAAI/bge-small-en-v1.5", 384)
    with raw_session_factory() as session:
        row = session.scalar(
            select(KnowledgeIndexGeneration).where(KnowledgeIndexGeneration.generation == live)
        )
        assert row is not None
        assert (row.embedding_model, row.embedding_dimension) == ("BAAI/bge-small-en-v1.5", 384)


def test_a_legacy_generation_reads_back_without_a_model(
    registry: GenerationRegistry, raw_session_factory: Callable[[], Session]
) -> None:
    with raw_session_factory() as session:
        session.add(
            KnowledgeIndexGeneration(
                generation="g-legacy",
                status=GenerationStatus.ACTIVE,
                corpus_version="v1",
                chunk_count=1,
            )
        )
        session.commit()

    assert registry.active_generation() == ActiveGeneration("g-legacy")
    assert registry.active() == "g-legacy"


def test_a_build_without_a_model_is_refused(registry: GenerationRegistry) -> None:
    with pytest.raises(ValueError, match="embedding model"):
        registry.begin(
            corpus_version="v1", chunk_count=1, embedding_model="", embedding_dimension=384
        )


def test_the_cache_exposes_the_live_identity(registry: GenerationRegistry) -> None:
    cache = ActiveGenerationCache(registry, ttl_seconds=3600)
    live = registry.begin(**_build(1))
    registry.activate(live)

    assert cache.current() == ActiveGeneration(live, "BAAI/bge-small-en-v1.5", 384)
