"""Substitution boundaries for Phase 5 retrieval components.

Stage 3: every index write and read is scoped to one knowledge generation.
Records carry ``generation_id`` and ``content_sha256``; searches only ever see
the generation they are given; a generation can be read back as a manifest for
validation and purged as a unit. See
``docs/stage-3/KNOWLEDGE_GENERATION_LIFECYCLE.md``.
"""

from __future__ import annotations

from typing import Protocol

from app.rag.models import (
    BackendHealth,
    DocumentChunk,
    RetrievalFilters,
    RetrievedCandidate,
)


class EmbeddingClient(Protocol):
    model_name: str
    dimension: int

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class RerankerClient(Protocol):
    model_name: str

    def rerank(self, query: str, texts: list[str], *, top_n: int) -> list[tuple[int, float]]: ...


class GenerationScopedIndex(Protocol):
    """Lifecycle operations shared by both knowledge indexes."""

    def ensure_ready(self) -> None: ...

    def ensure_generation_schema(self) -> None:
        """Prepare generation fields/indexes. Called only with write credentials."""
        ...

    def generation_manifest(self, generation_id: str) -> dict[str, str]:
        """``chunk_id -> content_sha256`` for every record of one generation."""
        ...

    def delete_generation(self, generation_id: str) -> None:
        """Remove every record of one generation. Idempotent."""
        ...

    def delete_unversioned(self) -> None:
        """Remove pre-Stage-3 records that carry no generation. Idempotent."""
        ...

    def count(self) -> int: ...

    def health(self) -> BackendHealth: ...

    def recreate(self) -> None: ...


class SemanticIndex(GenerationScopedIndex, Protocol):
    def upsert(
        self, chunks: list[DocumentChunk], vectors: list[list[float]], *, generation_id: str
    ) -> int: ...

    def search(
        self,
        vector: list[float],
        *,
        top_k: int,
        filters: RetrievalFilters,
        generation_id: str,
    ) -> list[RetrievedCandidate]: ...


class LexicalIndex(GenerationScopedIndex, Protocol):
    def upsert(self, chunks: list[DocumentChunk], *, generation_id: str) -> int: ...

    def search(
        self,
        query: str,
        *,
        top_k: int,
        filters: RetrievalFilters,
        generation_id: str,
    ) -> list[RetrievedCandidate]: ...
