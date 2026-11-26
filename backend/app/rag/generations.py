"""Knowledge-generation publication registry (Stage 3, finding A02).

The registry is the single authority on which immutable index snapshot readers
may see. ``SqlGenerationRegistry`` is the production implementation over the
``knowledge_generations`` table; ``InMemoryGenerationRegistry`` implements the
same contract for provider-free tests. Both enforce the same state machine:

    staging -> validated -> active -> retired -> purged
    staging|validated -> abandoned -> purged
    retired -> active (rollback, by compare-and-swap)

Publication is a compare-and-swap against the active generation observed when
staging began, so two concurrent publishers cannot both win. See
``docs/stage-3/KNOWLEDGE_GENERATION_LIFECYCLE.md``.
"""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol, cast

from sqlalchemy import select, text, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.exceptions import (
    KnowledgeGenerationNotFoundError,
    KnowledgePublicationConflictError,
)
from app.models.enums import KnowledgeGenerationState as State
from app.models.knowledge_generation import KnowledgeGeneration

#: Stable application-wide key for ``pg_advisory_xact_lock`` around publication.
PUBLICATION_LOCK_KEY = 0x4D46_4B47_0003  # "MFKG" + stage 3

Clock = Callable[[], datetime]


def utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class GenerationRecord:
    """Read-only view of one generation row."""

    id: str
    state: State
    base_generation_id: str | None
    corpus_version: str
    embedding_model: str
    embedding_dimension: int
    document_count: int
    chunk_count: int
    manifest_sha256: str
    failure_reason: str | None
    created_at: datetime
    activated_at: datetime | None = None
    retired_at: datetime | None = None

    def as_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "state": self.state.value,
            "base_generation_id": self.base_generation_id,
            "corpus_version": self.corpus_version,
            "embedding_model": self.embedding_model,
            "embedding_dimension": self.embedding_dimension,
            "document_count": self.document_count,
            "chunk_count": self.chunk_count,
            "manifest_sha256": self.manifest_sha256,
            "failure_reason": self.failure_reason,
            "created_at": self.created_at.isoformat(),
            "activated_at": self.activated_at.isoformat() if self.activated_at else None,
            "retired_at": self.retired_at.isoformat() if self.retired_at else None,
        }


@dataclass(frozen=True, slots=True)
class StagingRequest:
    base_generation_id: str | None
    corpus_version: str
    embedding_model: str
    embedding_dimension: int
    document_count: int
    chunk_count: int
    manifest_sha256: str


class ActiveGenerationReader(Protocol):
    """What a retrieval request needs: the one generation it may read."""

    def active(self) -> GenerationRecord | None: ...


class GenerationRegistry(ActiveGenerationReader, Protocol):
    def get(self, generation_id: str) -> GenerationRecord | None: ...

    def history(self, *, limit: int = 50) -> list[GenerationRecord]: ...

    def create_staging(self, request: StagingRequest) -> GenerationRecord: ...

    def mark_validated(self, generation_id: str) -> None: ...

    def publish(self, generation_id: str, *, expected_active_id: str | None) -> None: ...

    def reactivate(self, generation_id: str, *, expected_active_id: str | None) -> None: ...

    def mark_abandoned(self, generation_id: str, *, reason: str) -> bool: ...

    def mark_purged(self, generation_id: str) -> None: ...

    def stale_unpublished(self, *, created_before: datetime) -> list[GenerationRecord]: ...

    def purge_candidates(
        self, *, retired_before: datetime, keep_retired: int
    ) -> list[GenerationRecord]: ...

    def reset_all(self, *, reason: str) -> int: ...


_UNPUBLISHED = (State.STAGING, State.VALIDATED)


def _select_purge_candidates(
    records: list[GenerationRecord], *, retired_before: datetime, keep_retired: int
) -> list[GenerationRecord]:
    """Abandoned generations, plus retired ones outside the rollback/grace window."""
    abandoned = [record for record in records if record.state is State.ABANDONED]
    retired = sorted(
        (record for record in records if record.state is State.RETIRED),
        key=lambda record: record.retired_at or record.created_at,
        reverse=True,
    )
    expired = [
        record
        for record in retired[max(keep_retired, 0) :]
        if (record.retired_at or record.created_at) <= retired_before
    ]
    return abandoned + expired


class InMemoryGenerationRegistry:
    """Thread-safe in-process registry with the production state machine."""

    def __init__(self, *, clock: Clock = utc_now) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._records: dict[str, GenerationRecord] = {}
        self._order: list[str] = []

    def active(self) -> GenerationRecord | None:
        with self._lock:
            return self._active_locked()

    def _active_locked(self) -> GenerationRecord | None:
        active = [record for record in self._records.values() if record.state is State.ACTIVE]
        if len(active) > 1:  # pragma: no cover - invariant guard
            raise AssertionError("More than one active knowledge generation")
        return active[0] if active else None

    def get(self, generation_id: str) -> GenerationRecord | None:
        with self._lock:
            return self._records.get(generation_id)

    def history(self, *, limit: int = 50) -> list[GenerationRecord]:
        with self._lock:
            return [self._records[key] for key in reversed(self._order)][:limit]

    def create_staging(self, request: StagingRequest) -> GenerationRecord:
        record = GenerationRecord(
            id=str(uuid.uuid4()),
            state=State.STAGING,
            base_generation_id=request.base_generation_id,
            corpus_version=request.corpus_version,
            embedding_model=request.embedding_model,
            embedding_dimension=request.embedding_dimension,
            document_count=request.document_count,
            chunk_count=request.chunk_count,
            manifest_sha256=request.manifest_sha256,
            failure_reason=None,
            created_at=self._clock(),
        )
        with self._lock:
            self._records[record.id] = record
            self._order.append(record.id)
        return record

    def mark_validated(self, generation_id: str) -> None:
        with self._lock:
            record = self._records.get(generation_id)
            if record is None or record.state is not State.STAGING:
                raise KnowledgePublicationConflictError(
                    "The staged knowledge generation is no longer eligible for validation."
                )
            self._records[generation_id] = replace(record, state=State.VALIDATED)

    def publish(self, generation_id: str, *, expected_active_id: str | None) -> None:
        self._swap(generation_id, expected_active_id=expected_active_id, source=State.VALIDATED)

    def reactivate(self, generation_id: str, *, expected_active_id: str | None) -> None:
        with self._lock:
            record = self._records.get(generation_id)
            if record is None or record.state is not State.RETIRED:
                raise KnowledgeGenerationNotFoundError()
        self._swap(generation_id, expected_active_id=expected_active_id, source=State.RETIRED)

    def _swap(self, generation_id: str, *, expected_active_id: str | None, source: State) -> None:
        now = self._clock()
        with self._lock:
            active = self._active_locked()
            current = active.id if active else None
            target = self._records.get(generation_id)
            if current != expected_active_id or target is None or target.state is not source:
                raise KnowledgePublicationConflictError()
            if active is not None:
                self._records[active.id] = replace(active, state=State.RETIRED, retired_at=now)
            self._records[generation_id] = replace(
                target, state=State.ACTIVE, activated_at=now, retired_at=None
            )

    def mark_abandoned(self, generation_id: str, *, reason: str) -> bool:
        with self._lock:
            record = self._records.get(generation_id)
            if record is None or record.state not in _UNPUBLISHED:
                return False
            self._records[generation_id] = replace(
                record, state=State.ABANDONED, failure_reason=reason[:100]
            )
            return True

    def mark_purged(self, generation_id: str) -> None:
        with self._lock:
            record = self._records.get(generation_id)
            if record is None or record.state not in (State.RETIRED, State.ABANDONED):
                raise KnowledgeGenerationNotFoundError()
            self._records[generation_id] = replace(record, state=State.PURGED)

    def stale_unpublished(self, *, created_before: datetime) -> list[GenerationRecord]:
        with self._lock:
            return [
                record
                for record in self._records.values()
                if record.state in _UNPUBLISHED and record.created_at <= created_before
            ]

    def purge_candidates(
        self, *, retired_before: datetime, keep_retired: int
    ) -> list[GenerationRecord]:
        with self._lock:
            records = list(self._records.values())
        return _select_purge_candidates(
            records, retired_before=retired_before, keep_retired=keep_retired
        )

    def reset_all(self, *, reason: str) -> int:
        with self._lock:
            changed = 0
            for key, record in list(self._records.items()):
                if record.state is not State.PURGED:
                    self._records[key] = replace(
                        record, state=State.PURGED, failure_reason=reason[:100]
                    )
                    changed += 1
            return changed

    def advance_clock_for_tests(self, delta: timedelta) -> None:
        """Shift stored timestamps back, as if ``delta`` had elapsed."""
        with self._lock:
            for key, record in list(self._records.items()):
                self._records[key] = replace(
                    record,
                    created_at=record.created_at - delta,
                    retired_at=record.retired_at - delta if record.retired_at else None,
                )


def _to_record(row: KnowledgeGeneration) -> GenerationRecord:
    return GenerationRecord(
        id=str(row.id),
        state=row.state,
        base_generation_id=str(row.base_generation_id) if row.base_generation_id else None,
        corpus_version=row.corpus_version,
        embedding_model=row.embedding_model,
        embedding_dimension=row.embedding_dimension,
        document_count=row.document_count,
        chunk_count=row.chunk_count,
        manifest_sha256=row.manifest_sha256,
        failure_reason=row.failure_reason,
        created_at=row.created_at,
        activated_at=row.activated_at,
        retired_at=row.retired_at,
    )


def _rowcount(result: object) -> int:
    """DML statements return a ``CursorResult``; the generic type hides ``rowcount``."""
    return int(cast(CursorResult[Any], result).rowcount or 0)


def _uuid(value: str | None) -> uuid.UUID | None:
    if value is None:
        return None
    try:
        return uuid.UUID(value)
    except ValueError as exc:
        raise KnowledgeGenerationNotFoundError() from exc


class SqlGenerationRegistry:
    """Production registry: every operation is one short PostgreSQL transaction."""

    def __init__(self, session_factory: sessionmaker[Session], *, clock: Clock = utc_now) -> None:
        self._session_factory = session_factory
        self._clock = clock

    def active(self) -> GenerationRecord | None:
        with self._session_factory() as session:
            row = session.execute(
                select(KnowledgeGeneration).where(KnowledgeGeneration.state == State.ACTIVE)
            ).scalar_one_or_none()
            return _to_record(row) if row is not None else None

    def get(self, generation_id: str) -> GenerationRecord | None:
        with self._session_factory() as session:
            row = session.get(KnowledgeGeneration, _uuid(generation_id))
            return _to_record(row) if row is not None else None

    def history(self, *, limit: int = 50) -> list[GenerationRecord]:
        with self._session_factory() as session:
            rows = session.execute(
                select(KnowledgeGeneration)
                .order_by(KnowledgeGeneration.created_at.desc(), KnowledgeGeneration.id)
                .limit(limit)
            ).scalars()
            return [_to_record(row) for row in rows]

    def create_staging(self, request: StagingRequest) -> GenerationRecord:
        with self._session_factory() as session, session.begin():
            row = KnowledgeGeneration(
                id=uuid.uuid4(),
                state=State.STAGING,
                base_generation_id=_uuid(request.base_generation_id),
                corpus_version=request.corpus_version,
                embedding_model=request.embedding_model,
                embedding_dimension=request.embedding_dimension,
                document_count=request.document_count,
                chunk_count=request.chunk_count,
                manifest_sha256=request.manifest_sha256,
                created_at=self._clock(),
            )
            session.add(row)
            session.flush()
            return _to_record(row)

    def mark_validated(self, generation_id: str) -> None:
        with self._session_factory() as session, session.begin():
            result = session.execute(
                update(KnowledgeGeneration)
                .where(
                    KnowledgeGeneration.id == _uuid(generation_id),
                    KnowledgeGeneration.state == State.STAGING,
                )
                .values(state=State.VALIDATED, validated_at=self._clock())
            )
            if _rowcount(result) != 1:
                raise KnowledgePublicationConflictError(
                    "The staged knowledge generation is no longer eligible for validation."
                )

    def publish(self, generation_id: str, *, expected_active_id: str | None) -> None:
        self._swap(generation_id, expected_active_id=expected_active_id, source=State.VALIDATED)

    def reactivate(self, generation_id: str, *, expected_active_id: str | None) -> None:
        target = self.get(generation_id)
        if target is None or target.state is not State.RETIRED:
            raise KnowledgeGenerationNotFoundError()
        self._swap(generation_id, expected_active_id=expected_active_id, source=State.RETIRED)

    def _swap(self, generation_id: str, *, expected_active_id: str | None, source: State) -> None:
        target_id = _uuid(generation_id)
        now = self._clock()
        try:
            with self._session_factory() as session, session.begin():
                if session.get_bind().dialect.name == "postgresql":
                    session.execute(
                        text("SELECT pg_advisory_xact_lock(:key)"), {"key": PUBLICATION_LOCK_KEY}
                    )
                active = session.execute(
                    select(KnowledgeGeneration)
                    .where(KnowledgeGeneration.state == State.ACTIVE)
                    .with_for_update()
                ).scalar_one_or_none()
                current = str(active.id) if active is not None else None
                target = session.get(KnowledgeGeneration, target_id, with_for_update=True)
                if current != expected_active_id or target is None or target.state is not source:
                    raise KnowledgePublicationConflictError()
                if active is not None:
                    active.state = State.RETIRED
                    active.retired_at = now
                    # Retire first: the single-active index is checked per statement.
                    session.flush()
                target.state = State.ACTIVE
                target.activated_at = now
                target.retired_at = None
                session.flush()
        except IntegrityError as exc:
            # A concurrent first publication won the single-active index.
            raise KnowledgePublicationConflictError() from exc

    def mark_abandoned(self, generation_id: str, *, reason: str) -> bool:
        with self._session_factory() as session, session.begin():
            result = session.execute(
                update(KnowledgeGeneration)
                .where(
                    KnowledgeGeneration.id == _uuid(generation_id),
                    KnowledgeGeneration.state.in_(_UNPUBLISHED),
                )
                .values(
                    state=State.ABANDONED, abandoned_at=self._clock(), failure_reason=reason[:100]
                )
            )
            return _rowcount(result) == 1

    def mark_purged(self, generation_id: str) -> None:
        with self._session_factory() as session, session.begin():
            result = session.execute(
                update(KnowledgeGeneration)
                .where(
                    KnowledgeGeneration.id == _uuid(generation_id),
                    KnowledgeGeneration.state.in_((State.RETIRED, State.ABANDONED)),
                )
                .values(state=State.PURGED, purged_at=self._clock())
            )
            if _rowcount(result) != 1:
                raise KnowledgeGenerationNotFoundError()

    def stale_unpublished(self, *, created_before: datetime) -> list[GenerationRecord]:
        with self._session_factory() as session:
            rows = session.execute(
                select(KnowledgeGeneration).where(
                    KnowledgeGeneration.state.in_(_UNPUBLISHED),
                    KnowledgeGeneration.created_at <= created_before,
                )
            ).scalars()
            return [_to_record(row) for row in rows]

    def purge_candidates(
        self, *, retired_before: datetime, keep_retired: int
    ) -> list[GenerationRecord]:
        with self._session_factory() as session:
            rows = session.execute(
                select(KnowledgeGeneration).where(
                    KnowledgeGeneration.state.in_((State.RETIRED, State.ABANDONED))
                )
            ).scalars()
            records = [_to_record(row) for row in rows]
        return _select_purge_candidates(
            records, retired_before=retired_before, keep_retired=keep_retired
        )

    def reset_all(self, *, reason: str) -> int:
        with self._session_factory() as session, session.begin():
            result = session.execute(
                update(KnowledgeGeneration)
                .where(KnowledgeGeneration.state != State.PURGED)
                .values(state=State.PURGED, purged_at=self._clock(), failure_reason=reason[:100])
            )
            return _rowcount(result)
