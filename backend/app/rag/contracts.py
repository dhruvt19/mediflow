"""Substitution boundaries for Phase 5 retrieval components."""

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


class SemanticIndex(Protocol):
    def upsert(self, chunks: list[DocumentChunk], vectors: list[list[float]]) -> int: ...

    def delete_document_version(self, document_id: str, version: str) -> int: ...

    def search(
        self,
        vector: list[float],
        *,
        top_k: int,
        filters: RetrievalFilters,
    ) -> list[RetrievedCandidate]: ...

    def count(self) -> int: ...

    def health(self) -> BackendHealth: ...

    def ensure_ready(self) -> None: ...

    def recreate(self) -> None: ...

    def ensure_generation_mappings(self) -> None: ...

    def delete_generation(self, generation: str) -> None: ...


class LexicalIndex(Protocol):
    def upsert(self, chunks: list[DocumentChunk]) -> int: ...

    def delete_document_version(self, document_id: str, version: str) -> int: ...

    def search(
        self,
        query: str,
        *,
        top_k: int,
        filters: RetrievalFilters,
    ) -> list[RetrievedCandidate]: ...

    def count(self) -> int: ...

    def health(self) -> BackendHealth: ...

    def ensure_ready(self) -> None: ...

    def recreate(self) -> None: ...

    def ensure_generation_mappings(self) -> None: ...

    def delete_generation(self, generation: str) -> None: ...
