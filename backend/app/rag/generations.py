"""The knowledge base's active ingestion generation (AUD-021).

``GenerationRegistry`` records builds and performs the atomic switch in
PostgreSQL. ``ActiveGenerationCache`` gives retrieval the live generation
cheaply (a short TTL) and keeps the last known value if the database is
briefly unreachable, so a database blip never widens retrieval to every
generation.

Every build also records the embedding model and dimension that wrote its
vectors (AUD-051, AI-21), so retrieval can refuse to query a generation with a
model that produces a different embedding space.
"""

from __future__ import annotations

import secrets
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Protocol

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.models.knowledge_index_generation import GenerationStatus, KnowledgeIndexGeneration
from app.rag.models import ActiveGeneration

logger = get_logger(__name__)

__all__ = [
    "ActiveGeneration",
    "ActiveGenerationCache",
    "ActiveGenerationSource",
    "GenerationRegistry",
    "new_generation_label",
]

SessionFactory = Callable[[], Session]


class ActiveGenerationSource(Protocol):
    """What ``ActiveGenerationCache`` reads: ``GenerationRegistry`` or a test double."""

    def active_generation(self) -> ActiveGeneration | None: ...


def new_generation_label(now: datetime | None = None) -> str:
    """Sortable, unique label, e.g. ``g20261127T221500-3f9a1c``."""

    stamp = (now or datetime.now(UTC)).strftime("%Y%m%dT%H%M%S")
    return f"g{stamp}-{secrets.token_hex(3)}"


class GenerationRegistry:
    """Builds and the active-generation switch, each in its own short transaction."""

    def __init__(self, session_factory: SessionFactory) -> None:
        self._sessions = session_factory

    def active(self) -> str | None:
        current = self.active_generation()
        return current.generation if current is not None else None

    def active_generation(self) -> ActiveGeneration | None:
        """The live generation with its recorded embedding identity, if any is live."""

        with self._sessions() as session:
            row = session.execute(
                select(
                    KnowledgeIndexGeneration.generation,
                    KnowledgeIndexGeneration.embedding_model,
                    KnowledgeIndexGeneration.embedding_dimension,
                ).where(KnowledgeIndexGeneration.status == GenerationStatus.ACTIVE)
            ).one_or_none()
        if row is None:
            return None
        return ActiveGeneration(
            generation=row.generation,
            embedding_model=row.embedding_model,
            embedding_dimension=row.embedding_dimension,
        )

    def begin(
        self,
        *,
        corpus_version: str,
        chunk_count: int,
        embedding_model: str,
        embedding_dimension: int,
    ) -> str:
        """Register a build, recording the embedding model that writes its vectors."""

        if not embedding_model or embedding_dimension <= 0:
            raise ValueError("A generation needs its embedding model and dimension.")
        label = new_generation_label()
        with self._sessions() as session:
            session.add(
                KnowledgeIndexGeneration(
                    generation=label,
                    status=GenerationStatus.BUILDING,
                    corpus_version=corpus_version,
                    chunk_count=chunk_count,
                    embedding_model=embedding_model,
                    embedding_dimension=embedding_dimension,
                )
            )
            session.commit()
        return label

    def activate(self, generation: str) -> str | None:
        """Make ``generation`` live and retire the previous one, atomically.

        Returns the generation that was live before, if any.
        """

        now = datetime.now(UTC)
        with self._sessions() as session:
            previous = session.scalar(
                select(KnowledgeIndexGeneration.generation)
                .where(KnowledgeIndexGeneration.status == GenerationStatus.ACTIVE)
                .with_for_update()
            )
            session.execute(
                update(KnowledgeIndexGeneration)
                .where(KnowledgeIndexGeneration.status == GenerationStatus.ACTIVE)
                .values(status=GenerationStatus.RETIRED, retired_at=now)
            )
            updated = session.execute(
                update(KnowledgeIndexGeneration)
                .where(
                    KnowledgeIndexGeneration.generation == generation,
                    KnowledgeIndexGeneration.status == GenerationStatus.BUILDING,
                )
                .values(status=GenerationStatus.ACTIVE, activated_at=now)
            )
            if updated.rowcount != 1:  # type: ignore[attr-defined]
                session.rollback()
                raise RuntimeError(f"Generation {generation} is not a build in progress.")
            session.commit()
        return previous

    def fail(self, generation: str) -> None:
        with self._sessions() as session:
            session.execute(
                update(KnowledgeIndexGeneration)
                .where(
                    KnowledgeIndexGeneration.generation == generation,
                    KnowledgeIndexGeneration.status == GenerationStatus.BUILDING,
                )
                .values(status=GenerationStatus.FAILED)
            )
            session.commit()


class ActiveGenerationCache:
    """The live generation for retrieval, refreshed at most every ``ttl`` seconds.

    Calling the cache returns the live generation's label (``None`` when none
    is live); ``current()`` returns it with its embedding identity. Both read
    the same cached value.
    """

    def __init__(self, registry: ActiveGenerationSource, *, ttl_seconds: float = 15.0) -> None:
        self._registry = registry
        self._ttl = ttl_seconds
        self._lock = threading.Lock()
        self._value: ActiveGeneration | None = None
        self._loaded_at = float("-inf")

    def __call__(self) -> str | None:
        current = self.current()
        return current.generation if current is not None else None

    def current(self) -> ActiveGeneration | None:
        now = time.monotonic()
        if now - self._loaded_at < self._ttl:
            return self._value
        with self._lock:
            if now - self._loaded_at < self._ttl:
                return self._value
            try:
                self._value = self._registry.active_generation()
            except Exception as exc:  # noqa: BLE001 - keep serving the last known value  # pylint: disable=broad-exception-caught
                logger.warning(
                    "Active knowledge generation unavailable; keeping last known value",
                    extra={"error_type": type(exc).__name__},
                )
            self._loaded_at = now
            return self._value

    def invalidate(self) -> None:
        with self._lock:
            self._loaded_at = float("-inf")
