"""Repeatable ingestion: parse -> chunk -> embed -> upsert both indexes.

Consistency model (AUD-021). Qdrant and Elasticsearch are independent, so a
full rebuild never edits the live data in place:

1. a new *generation* is registered in PostgreSQL as ``building``, with the
   embedding model and dimension that write its vectors (AUD-051);
2. every chunk is written to both stores stamped with that generation, beside
   the live one (distinct storage ids, same logical ``chunk_id``);
3. both stores are counted for the new generation - it must be complete in
   both;
4. only then the generation becomes ``active`` in one database transaction,
   which retrieval reads, so the switch is atomic for every reader;
5. the previous generation (and any pre-generation chunks) is deleted.

If any step before 4 fails, the partial build is deleted and marked
``failed``; the previous generation keeps serving untouched. Without a
registry (tests, legacy callers) ingestion upserts in place as before.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from app.core.exceptions import KnowledgeEmbeddingError, KnowledgeIngestionError
from app.core.logging import get_logger
from app.rag.chunking import chunk_document
from app.rag.contracts import EmbeddingClient, LexicalIndex, SemanticIndex
from app.rag.models import DocumentChunk, IngestionReport, SourceDocument
from app.rag.parsing import load_corpus

if TYPE_CHECKING:
    from app.rag.generations import GenerationRegistry

logger = get_logger(__name__)

CORPUS_VERSION = "1.0.0"
EMBED_BATCH_SIZE = 32


class IngestionService:
    def __init__(
        self,
        semantic_index: SemanticIndex,
        lexical_index: LexicalIndex,
        embeddings: EmbeddingClient,
        *,
        generations: GenerationRegistry | None = None,
        on_activated: Callable[[], None] | None = None,
    ) -> None:
        self._semantic_index = semantic_index
        self._lexical_index = lexical_index
        self._embeddings = embeddings
        self._generations = generations
        self._on_activated = on_activated

    def ingest_corpus(
        self,
        corpus_root: Path | None = None,
        *,
        replace_existing: bool = True,
    ) -> IngestionReport:
        documents = load_corpus(corpus_root)
        chunks: list[DocumentChunk] = []
        for document in documents:
            chunks.extend(chunk_document(document))
        if self._generations is not None:
            # A whole corpus is a full rebuild: a new generation replaces the live one.
            return self.rebuild_generation(chunks, document_count=len(documents))
        return self.ingest_chunks(
            chunks,
            document_count=len(documents),
            replace_existing=replace_existing,
        )

    def ingest_documents(
        self,
        documents: list[SourceDocument],
        *,
        replace_existing: bool = True,
    ) -> IngestionReport:
        chunks: list[DocumentChunk] = []
        for document in documents:
            chunks.extend(chunk_document(document))
        return self.ingest_chunks(
            chunks,
            document_count=len(documents),
            replace_existing=replace_existing,
        )

    def ingest_chunks(
        self,
        chunks: list[DocumentChunk],
        *,
        document_count: int,
        replace_existing: bool = True,
    ) -> IngestionReport:
        errors: list[str] = []
        qdrant_ok = False
        elasticsearch_ok = False
        qdrant_upserted = 0
        elasticsearch_upserted = 0

        try:
            self._semantic_index.ensure_ready()
            self._lexical_index.ensure_ready()
        except Exception as exc:
            raise KnowledgeIngestionError(
                "Knowledge indexes could not be initialized before ingestion."
            ) from exc

        if replace_existing:
            versions = {(chunk.document_id, chunk.version) for chunk in chunks}
            for document_id, version in sorted(versions):
                try:
                    self._semantic_index.delete_document_version(document_id, version)
                    self._lexical_index.delete_document_version(document_id, version)
                except Exception as exc:
                    errors.append(
                        f"delete failed for {document_id}@{version}: {type(exc).__name__}"
                    )

        try:
            vectors = self._embed_batches(chunks)
        except KnowledgeEmbeddingError:
            raise
        except Exception as exc:
            raise KnowledgeEmbeddingError() from exc

        try:
            qdrant_upserted = self._semantic_index.upsert(chunks, vectors)
            qdrant_ok = True
        except Exception as exc:
            errors.append(f"qdrant upsert failed: {type(exc).__name__}")
            logger.exception("Qdrant ingestion upsert failed")

        try:
            elasticsearch_upserted = self._lexical_index.upsert(chunks)
            elasticsearch_ok = True
        except Exception as exc:
            errors.append(f"elasticsearch upsert failed: {type(exc).__name__}")
            logger.exception("Elasticsearch ingestion upsert failed")

        partial = qdrant_ok != elasticsearch_ok
        report = IngestionReport(
            corpus_version=CORPUS_VERSION,
            document_count=document_count,
            chunk_count=len(chunks),
            qdrant_upserted=qdrant_upserted,
            elasticsearch_upserted=elasticsearch_upserted,
            qdrant_ok=qdrant_ok,
            elasticsearch_ok=elasticsearch_ok,
            partial_failure=partial,
            errors=tuple(errors),
        )
        if not report.success:
            logger.error(
                "Knowledge ingestion incomplete (partial_failure=%s, errors=%s)",
                report.partial_failure,
                len(report.errors),
            )
        else:
            logger.info(
                "Knowledge ingestion completed (documents=%s, chunks=%s, corpus_version=%s)",
                document_count,
                len(chunks),
                CORPUS_VERSION,
            )
        return report

    def rebuild_generation(
        self, chunks: list[DocumentChunk], *, document_count: int
    ) -> IngestionReport:
        """Build, verify and atomically activate a new generation (AUD-021)."""

        if self._generations is None:
            raise KnowledgeIngestionError("Generation rebuilds need a generation registry.")
        semantic, lexical = self._semantic_index, self._lexical_index
        try:
            for index in (semantic, lexical):
                index.ensure_ready()
                index.ensure_generation_mappings()
        except Exception as exc:
            raise KnowledgeIngestionError(
                "Knowledge indexes could not be initialized before ingestion."
            ) from exc

        previous = self._generations.active()
        changed = self._changed_without_version(chunks, previous)
        # AUD-051 (AI-21): the generation records the model that writes its vectors,
        # so retrieval can refuse to query it with a different model.
        generation = self._generations.begin(
            corpus_version=CORPUS_VERSION,
            chunk_count=len(chunks),
            embedding_model=self._embeddings.model_name,
            embedding_dimension=self._embeddings.dimension,
        )
        stamped = [dataclasses.replace(chunk, index_generation=generation) for chunk in chunks]
        errors: list[str] = []
        qdrant_ok = elasticsearch_ok = False
        qdrant_upserted = elasticsearch_upserted = 0
        try:
            vectors = self._embed_batches(stamped)
            qdrant_upserted = semantic.upsert(stamped, vectors)
            qdrant_ok = semantic.count_generation(generation) == len(stamped)  # type: ignore[attr-defined]
            elasticsearch_upserted = lexical.upsert(stamped)
            elasticsearch_ok = lexical.count_generation(generation) == len(stamped)  # type: ignore[attr-defined]
            if not (qdrant_ok and elasticsearch_ok):
                errors.append("verification failed: a store does not hold the whole generation")
        except Exception as exc:  # noqa: BLE001 - reported, and the build is rolled back  # pylint: disable=broad-exception-caught
            errors.append(f"build failed: {type(exc).__name__}")
            logger.exception("Knowledge generation build failed")

        activated = False
        retired_removed = 0
        if qdrant_ok and elasticsearch_ok:
            before = semantic.count()
            self._generations.activate(generation)
            activated = True
            if self._on_activated is not None:
                self._on_activated()
            try:
                semantic.delete_all_except_generation(generation)  # type: ignore[attr-defined]
                lexical.delete_all_except_generation(generation)  # type: ignore[attr-defined]
                retired_removed = max(before - len(stamped), 0)
            except Exception as exc:  # noqa: BLE001 - live data is already correct  # pylint: disable=broad-exception-caught
                errors.append(f"retired generation cleanup incomplete: {type(exc).__name__}")
        else:
            self._discard_build(generation, errors)

        report = IngestionReport(
            corpus_version=CORPUS_VERSION,
            document_count=document_count,
            chunk_count=len(stamped),
            qdrant_upserted=qdrant_upserted,
            elasticsearch_upserted=elasticsearch_upserted,
            qdrant_ok=qdrant_ok,
            elasticsearch_ok=elasticsearch_ok,
            partial_failure=qdrant_ok != elasticsearch_ok,
            errors=tuple(errors),
            index_generation=generation,
            activated=activated,
            changed_without_version=changed,
            retired_removed=retired_removed,
        )
        log = logger.info if activated else logger.error
        log(
            "Knowledge generation %s (generation=%s, chunks=%s, previous=%s, changed=%s)",
            "activated" if activated else "rolled back",
            generation,
            len(stamped),
            previous,
            len(changed),
        )
        return report

    def _discard_build(self, generation: str, errors: list[str]) -> None:
        """Remove a failed build from both stores; the live generation is untouched."""

        for index in (self._semantic_index, self._lexical_index):
            try:
                index.delete_generation(generation)
            except Exception as exc:  # noqa: BLE001 - invisible to retrieval either way  # pylint: disable=broad-exception-caught
                errors.append(f"failed build cleanup incomplete: {type(exc).__name__}")
        assert self._generations is not None
        self._generations.fail(generation)

    def _changed_without_version(
        self, chunks: list[DocumentChunk], previous: str | None
    ) -> tuple[str, ...]:
        """Chunks whose text changed while their id (document, version, position) did not.

        That means a document was edited without a version bump: its old and
        new text would share citations. Reported, so the corpus owner can bump
        the version; not silently accepted.
        """

        if previous is None:
            return ()
        try:
            known = self._semantic_index.generation_hashes(previous)  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001 - detection is advisory  # pylint: disable=broad-exception-caught
            return ()
        return tuple(
            sorted(
                chunk.chunk_id
                for chunk in chunks
                if known.get(chunk.chunk_id) not in (None, "", chunk.content_sha256)
            )
        )

    def _embed_batches(self, chunks: list[DocumentChunk]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(chunks), EMBED_BATCH_SIZE):
            batch = chunks[start : start + EMBED_BATCH_SIZE]
            vectors.extend(self._embeddings.embed_documents([chunk.text for chunk in batch]))
        return vectors
