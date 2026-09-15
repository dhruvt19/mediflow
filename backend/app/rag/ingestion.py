"""Repeatable ingestion: parse -> chunk -> embed -> upsert both indexes.

Consistency model: Qdrant and Elasticsearch are independent. A run that
writes one backend and fails on the other is reported as
``partial_failure=True``. Re-running ingestion upserts by deterministic
chunk id and replaces a document version after deleting the prior
version's points/docs.
"""

from __future__ import annotations

from pathlib import Path

from app.core.exceptions import KnowledgeEmbeddingError, KnowledgeIngestionError
from app.core.logging import get_logger
from app.rag.chunking import chunk_document
from app.rag.contracts import EmbeddingClient, LexicalIndex, SemanticIndex
from app.rag.models import DocumentChunk, IngestionReport, SourceDocument
from app.rag.parsing import load_corpus

logger = get_logger(__name__)

CORPUS_VERSION = "1.0.0"
EMBED_BATCH_SIZE = 32


class IngestionService:
    def __init__(
        self,
        semantic_index: SemanticIndex,
        lexical_index: LexicalIndex,
        embeddings: EmbeddingClient,
    ) -> None:
        self._semantic_index = semantic_index
        self._lexical_index = lexical_index
        self._embeddings = embeddings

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

    def _embed_batches(self, chunks: list[DocumentChunk]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(chunks), EMBED_BATCH_SIZE):
            batch = chunks[start : start + EMBED_BATCH_SIZE]
            vectors.extend(self._embeddings.embed_documents([chunk.text for chunk in batch]))
        return vectors
