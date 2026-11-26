"""Knowledge ingestion as safe generation publication (Stage 3, finding A02).

Every run publishes a *complete snapshot* of exactly the documents it is given:

1. prepare: chunk, reject ambiguous snapshots, fingerprint every chunk;
2. replay check: an identical snapshot already active is reported ``unchanged``;
3. embed everything (no index has been touched yet);
4. stage: record a ``staging`` generation, write both indexes under its id;
5. validate: read back both indexes and compare with the manifest;
6. publish: compare-and-swap the active generation in PostgreSQL.

A failure at any step leaves the active generation untouched; the new
generation is ``abandoned`` and its records purged (now, or by garbage
collection after a crash). Qdrant and Elasticsearch are never assumed to commit
atomically with each other or with PostgreSQL: a generation is complete and
verified in both before the SQL commit makes it visible. See
``docs/stage-3/KNOWLEDGE_GENERATION_LIFECYCLE.md``.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError

from app.core.exceptions import (
    AppError,
    KnowledgeEmbeddingError,
    KnowledgeGenerationNotFoundError,
    KnowledgeIngestionError,
    KnowledgeNotInitializedError,
    KnowledgePublicationConflictError,
    KnowledgeSnapshotInvalidError,
)
from app.core.logging import get_logger
from app.models.enums import KnowledgeGenerationState
from app.rag.chunking import chunk_document
from app.rag.contracts import EmbeddingClient, LexicalIndex, SemanticIndex
from app.rag.fingerprints import chunk_content_sha256, manifest_sha256
from app.rag.generations import (
    Clock,
    GenerationRecord,
    GenerationRegistry,
    StagingRequest,
    utc_now,
)
from app.rag.models import DocumentChunk, IngestionReport, SourceDocument
from app.rag.parsing import load_corpus

logger = get_logger(__name__)

CORPUS_VERSION = "1.0.0"
EMBED_BATCH_SIZE = 32


@dataclass(frozen=True, slots=True)
class GenerationRetention:
    """How long superseded and unfinished generations are kept (see design)."""

    #: A retired generation stays readable at least this long after retirement.
    retired_grace: timedelta = timedelta(minutes=15)
    #: The most recent retired generations kept for rollback regardless of age.
    keep_retired: int = 1
    #: An unpublished generation older than this is treated as a crashed run.
    stale_after: timedelta = timedelta(hours=1)


@dataclass(slots=True)
class GarbageReport:
    abandoned: list[str] = field(default_factory=list)
    purged: list[str] = field(default_factory=list)
    purge_failed: list[str] = field(default_factory=list)
    unversioned_purged: bool = False

    def as_dict(self) -> dict[str, object]:
        return {
            "abandoned": self.abandoned,
            "purged": self.purged,
            "purge_failed": self.purge_failed,
            "unversioned_purged": self.unversioned_purged,
        }


@dataclass(slots=True)
class _Run:
    """What one ingestion run has done so far; becomes its report."""

    chunks: list[DocumentChunk]
    document_count: int
    base_id: str | None
    generation_id: str | None = None
    qdrant_ok: bool = False
    elasticsearch_ok: bool = False
    errors: list[str] = field(default_factory=list)

    def report(self, outcome: str) -> IngestionReport:
        written = len(self.chunks) if outcome == "published" else 0
        return IngestionReport(
            corpus_version=CORPUS_VERSION,
            document_count=self.document_count,
            chunk_count=len(self.chunks),
            qdrant_upserted=written,
            elasticsearch_upserted=written,
            qdrant_ok=self.qdrant_ok,
            elasticsearch_ok=self.elasticsearch_ok,
            partial_failure=self.qdrant_ok != self.elasticsearch_ok,
            errors=tuple(self.errors),
            outcome=outcome,
            generation_id=self.generation_id,
            previous_generation_id=self.base_id,
        )


class _StageFailure(Exception):
    """A staged generation could not be completed; the active one is untouched."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class IngestionService:
    def __init__(
        self,
        semantic_index: SemanticIndex,
        lexical_index: LexicalIndex,
        embeddings: EmbeddingClient,
        *,
        generations: GenerationRegistry,
        retention: GenerationRetention | None = None,
        clock: Clock = utc_now,
    ) -> None:
        self._semantic_index = semantic_index
        self._lexical_index = lexical_index
        self._embeddings = embeddings
        self._generations = generations
        self._retention = retention or GenerationRetention()
        self._clock = clock

    @property
    def generations(self) -> GenerationRegistry:
        return self._generations

    def ingest_corpus(self, corpus_root: Path | None = None) -> IngestionReport:
        return self.ingest_documents(load_corpus(corpus_root))

    def ingest_documents(self, documents: list[SourceDocument]) -> IngestionReport:
        chunks: list[DocumentChunk] = []
        for document in documents:
            chunks.extend(chunk_document(document))
        return self.ingest_chunks(chunks, document_count=len(documents))

    def ingest_chunks(self, chunks: list[DocumentChunk], *, document_count: int) -> IngestionReport:
        manifest = _validated_manifest(chunks)
        digest = manifest_sha256(
            manifest,
            embedding_model=self._embeddings.model_name,
            dimension=self._embeddings.dimension,
        )
        self._prepare_indexes()

        active = self._generations.active()
        run = _Run(
            chunks=chunks,
            document_count=document_count,
            base_id=active.id if active is not None else None,
        )
        if active is not None and active.manifest_sha256 == digest:
            logger.info(
                "Knowledge snapshot unchanged; active generation kept",
                extra={"event": "rag.ingestion.unchanged", "generation_id": active.id},
            )
            run.generation_id = active.id
            run.qdrant_ok = run.elasticsearch_ok = True
            return run.report("unchanged")

        # Embedding happens before any index write: a failure here cannot
        # change what readers see.
        vectors = self._embed_checked(chunks)
        run.generation_id = self._generations.create_staging(
            StagingRequest(
                base_generation_id=run.base_id,
                corpus_version=CORPUS_VERSION,
                embedding_model=self._embeddings.model_name,
                embedding_dimension=self._embeddings.dimension,
                document_count=document_count,
                chunk_count=len(chunks),
                manifest_sha256=digest,
            )
        ).id
        return self._stage_and_publish(run, vectors, manifest)

    def _prepare_indexes(self) -> None:
        try:
            for index in (self._semantic_index, self._lexical_index):
                index.ensure_ready()
                index.ensure_generation_schema()
        except Exception as exc:
            raise KnowledgeIngestionError(
                "Knowledge indexes could not be initialized before ingestion."
            ) from exc

    def _embed_checked(self, chunks: list[DocumentChunk]) -> list[list[float]]:
        try:
            vectors = self._embed_batches(chunks)
        except KnowledgeEmbeddingError:
            raise
        except Exception as exc:
            raise KnowledgeEmbeddingError() from exc
        dimension = self._embeddings.dimension
        if len(vectors) != len(chunks) or any(len(vector) != dimension for vector in vectors):
            raise KnowledgeEmbeddingError("Embedding output did not match the staged chunks.")
        return vectors

    def _stage_and_publish(
        self, run: _Run, vectors: list[list[float]], manifest: dict[str, str]
    ) -> IngestionReport:
        generation_id = run.generation_id
        assert generation_id is not None
        try:
            self._write(run, vectors)
            self._validate(generation_id, manifest, run.errors)
            self._generations.mark_validated(generation_id)
            self._generations.publish(generation_id, expected_active_id=run.base_id)
        except _StageFailure as failure:
            self._abandon(generation_id, failure.reason)
            logger.error(
                "Knowledge ingestion failed; active generation unchanged (reason=%s, errors=%s)",
                failure.reason,
                len(run.errors),
            )
            return run.report("failed")
        except KnowledgePublicationConflictError:
            self._abandon(generation_id, "publish_conflict")
            raise
        except Exception:
            self._abandon(generation_id, "unexpected_error")
            raise

        logger.info(
            "Knowledge generation published (documents=%s, chunks=%s, generation_id=%s)",
            run.document_count,
            len(run.chunks),
            generation_id,
        )
        try:
            self.collect_garbage()
        except (AppError, SQLAlchemyError):
            # Publication already succeeded; cleanup is retried by the next run or `rag gc`.
            logger.warning("Post-publication garbage collection failed", exc_info=True)
        return run.report("published")

    def _write(self, run: _Run, vectors: list[list[float]]) -> None:
        """Write both indexes; adapters report backend faults as ``AppError``."""
        generation_id = run.generation_id
        assert generation_id is not None
        try:
            self._semantic_index.upsert(run.chunks, vectors, generation_id=generation_id)
            run.qdrant_ok = True
        except AppError as exc:
            run.errors.append(f"qdrant upsert failed: {type(exc).__name__}")
            logger.warning("Qdrant staging write failed", exc_info=True)
        try:
            self._lexical_index.upsert(run.chunks, generation_id=generation_id)
            run.elasticsearch_ok = True
        except AppError as exc:
            run.errors.append(f"elasticsearch upsert failed: {type(exc).__name__}")
            logger.warning("Elasticsearch staging write failed", exc_info=True)
        if not (run.qdrant_ok and run.elasticsearch_ok):
            raise _StageFailure("write_failed")

    def _validate(self, generation_id: str, manifest: dict[str, str], errors: list[str]) -> None:
        for name, index in (
            ("qdrant", self._semantic_index),
            ("elasticsearch", self._lexical_index),
        ):
            try:
                observed = index.generation_manifest(generation_id)
            except AppError as exc:
                errors.append(f"{name} read-back failed: {type(exc).__name__}")
                raise _StageFailure("validation_unavailable") from exc
            if observed != manifest:
                missing = len(set(manifest) - set(observed))
                extra = len(set(observed) - set(manifest))
                changed = sum(
                    1 for key in set(manifest) & set(observed) if manifest[key] != observed[key]
                )
                errors.append(
                    f"{name} validation mismatch: missing={missing} extra={extra} changed={changed}"
                )
                raise _StageFailure("validation_mismatch")

    def _abandon(self, generation_id: str, reason: str) -> None:
        try:
            self._generations.mark_abandoned(generation_id, reason=reason)
            self._purge(generation_id)
        except (AppError, SQLAlchemyError):
            # The generation stays invisible; garbage collection retries the purge.
            logger.warning(
                "Abandoned generation cleanup deferred",
                extra={"event": "rag.generation.cleanup_deferred", "generation_id": generation_id},
            )

    def _purge(self, generation_id: str) -> None:
        record = self._generations.get(generation_id)
        if record is None or record.state not in (
            KnowledgeGenerationState.RETIRED,
            KnowledgeGenerationState.ABANDONED,
        ):
            raise KnowledgeGenerationNotFoundError()
        for index in (self._semantic_index, self._lexical_index):
            index.delete_generation(generation_id)
            if index.generation_manifest(generation_id):
                raise KnowledgeIngestionError("A purged generation still has index records.")
        self._generations.mark_purged(generation_id)

    def collect_garbage(self, *, purge_unversioned: bool = False) -> GarbageReport:
        """Abandon crashed runs and purge generations outside the retention window."""
        now = self._clock()
        report = GarbageReport()
        for record in self._generations.stale_unpublished(
            created_before=now - self._retention.stale_after
        ):
            if self._generations.mark_abandoned(record.id, reason="stale_after_crash"):
                report.abandoned.append(record.id)
        for record in self._generations.purge_candidates(
            retired_before=now - self._retention.retired_grace,
            keep_retired=self._retention.keep_retired,
        ):
            try:
                self._purge(record.id)
                report.purged.append(record.id)
            except (AppError, SQLAlchemyError):
                report.purge_failed.append(record.id)
                logger.warning(
                    "Generation purge failed; will retry",
                    extra={"event": "rag.generation.purge_failed", "generation_id": record.id},
                )
        if purge_unversioned:
            if self._generations.active() is None:
                raise KnowledgeNotInitializedError(
                    "Refusing to purge unversioned records before a generation is active."
                )
            self._semantic_index.delete_unversioned()
            self._lexical_index.delete_unversioned()
            report.unversioned_purged = True
        return report

    def rollback(self, generation_id: str) -> GenerationRecord:
        """Re-activate a retired generation after verifying its data is intact."""
        target = self._generations.get(generation_id)
        if target is None or target.state is not KnowledgeGenerationState.RETIRED:
            raise KnowledgeGenerationNotFoundError()
        for index in (self._semantic_index, self._lexical_index):
            observed = manifest_sha256(
                index.generation_manifest(generation_id),
                embedding_model=target.embedding_model,
                dimension=target.embedding_dimension,
            )
            if observed != target.manifest_sha256:
                raise KnowledgeGenerationNotFoundError(
                    "The retired generation's index data is incomplete; it cannot be re-activated."
                )
        active = self._generations.active()
        self._generations.reactivate(
            generation_id, expected_active_id=active.id if active is not None else None
        )
        record = self._generations.get(generation_id)
        assert record is not None
        return record

    def _embed_batches(self, chunks: list[DocumentChunk]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(chunks), EMBED_BATCH_SIZE):
            batch = chunks[start : start + EMBED_BATCH_SIZE]
            vectors.extend(self._embeddings.embed_documents([chunk.text for chunk in batch]))
        return vectors


def _validated_manifest(chunks: list[DocumentChunk]) -> dict[str, str]:
    """Reject snapshots a reader could not interpret unambiguously."""
    if not chunks:
        raise KnowledgeSnapshotInvalidError("A knowledge snapshot must contain at least one chunk.")
    versions: dict[str, set[str]] = defaultdict(set)
    manifest: dict[str, str] = {}
    for chunk in chunks:
        versions[chunk.document_id].add(chunk.version)
        if chunk.chunk_id in manifest:
            raise KnowledgeSnapshotInvalidError("A knowledge snapshot contains duplicate chunks.")
        manifest[chunk.chunk_id] = chunk_content_sha256(chunk)
    if any(len(found) > 1 for found in versions.values()):
        # One snapshot = one version per document; a superseded version must
        # be left out, so it disappears from the published generation.
        raise KnowledgeSnapshotInvalidError(
            "A knowledge snapshot may contain only one version of each document."
        )
    return manifest
