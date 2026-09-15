"""In-memory Qdrant/Elasticsearch stand-ins for unit tests."""

from __future__ import annotations

from app.rag.models import BackendHealth, DocumentChunk, RetrievalFilters, RetrievedCandidate


def _matches(chunk: DocumentChunk, filters: RetrievalFilters) -> bool:
    if filters.category and chunk.category != filters.category:
        return False
    if filters.document_type and chunk.document_type != filters.document_type:
        return False
    if filters.version and chunk.version != filters.version:
        return False
    if filters.department and chunk.department != filters.department:
        return False
    return not (filters.tags and not set(filters.tags).intersection(chunk.tags))


def _cosine(left: list[float], right: list[float]) -> float:
    return float(sum(a * b for a, b in zip(left, right, strict=True)))


class InMemorySemanticIndex:
    def __init__(self, *, name: str = "test_qdrant") -> None:
        self.collection_name = name
        self._points: dict[str, tuple[DocumentChunk, list[float]]] = {}
        self.fail_search = False
        self.fail_upsert = False

    def ensure_ready(self) -> None:
        return None

    def recreate(self) -> None:
        self._points.clear()

    def upsert(self, chunks: list[DocumentChunk], vectors: list[list[float]]) -> int:
        if self.fail_upsert:
            raise RuntimeError("qdrant down")
        for chunk, vector in zip(chunks, vectors, strict=True):
            self._points[chunk.chunk_id] = (chunk, vector)
        return len(chunks)

    def delete_document_version(self, document_id: str, version: str) -> int:
        remove = [
            key
            for key, (chunk, _) in self._points.items()
            if chunk.document_id == document_id and chunk.version == version
        ]
        for key in remove:
            del self._points[key]
        return len(remove)

    def search(
        self,
        vector: list[float],
        *,
        top_k: int,
        filters: RetrievalFilters,
    ) -> list[RetrievedCandidate]:
        if self.fail_search:
            raise RuntimeError("qdrant down")
        scored: list[tuple[float, DocumentChunk]] = []
        for chunk, stored in self._points.values():
            if not _matches(chunk, filters):
                continue
            scored.append((_cosine(vector, stored), chunk))
        scored.sort(key=lambda item: (-item[0], item[1].chunk_id))
        results: list[RetrievedCandidate] = []
        for rank, (score, chunk) in enumerate(scored[:top_k], start=1):
            results.append(
                RetrievedCandidate(chunk=chunk, score=score, rank=rank, backend="qdrant")
            )
        return results

    def count(self) -> int:
        return len(self._points)

    def health(self) -> BackendHealth:
        return BackendHealth(
            name="qdrant",
            reachable=not self.fail_search,
            configured=True,
            initialized=True,
            detail="ok",
        )


class InMemoryLexicalIndex:
    def __init__(self, *, name: str = "test_es") -> None:
        self.index_name = name
        self._docs: dict[str, DocumentChunk] = {}
        self.fail_search = False
        self.fail_upsert = False

    def ensure_ready(self) -> None:
        return None

    def recreate(self) -> None:
        self._docs.clear()

    def upsert(self, chunks: list[DocumentChunk]) -> int:
        if self.fail_upsert:
            raise RuntimeError("elasticsearch down")
        for chunk in chunks:
            self._docs[chunk.chunk_id] = chunk
        return len(chunks)

    def delete_document_version(self, document_id: str, version: str) -> int:
        remove = [
            key
            for key, chunk in self._docs.items()
            if chunk.document_id == document_id and chunk.version == version
        ]
        for key in remove:
            del self._docs[key]
        return len(remove)

    def search(
        self,
        query: str,
        *,
        top_k: int,
        filters: RetrievalFilters,
    ) -> list[RetrievedCandidate]:
        if self.fail_search:
            raise RuntimeError("elasticsearch down")
        tokens = set(query.lower().split())
        scored: list[tuple[float, DocumentChunk]] = []
        for chunk in self._docs.values():
            if not _matches(chunk, filters):
                continue
            haystack = f"{chunk.text} {chunk.title} {chunk.section}".lower()
            score = float(sum(1 for token in tokens if token in haystack))
            if score <= 0:
                continue
            scored.append((score, chunk))
        scored.sort(key=lambda item: (-item[0], item[1].chunk_id))
        results: list[RetrievedCandidate] = []
        for rank, (score, chunk) in enumerate(scored[:top_k], start=1):
            results.append(
                RetrievedCandidate(chunk=chunk, score=score, rank=rank, backend="elasticsearch")
            )
        return results

    def count(self) -> int:
        return len(self._docs)

    def health(self) -> BackendHealth:
        return BackendHealth(
            name="elasticsearch",
            reachable=not self.fail_search,
            configured=True,
            initialized=True,
            detail="ok",
        )


class IdentityReranker:
    model_name = "identity-reranker-test"

    def rerank(self, query: str, texts: list[str], *, top_n: int) -> list[tuple[int, float]]:
        _ = query
        scores = [(index, float(len(texts) - index)) for index in range(len(texts))]
        return scores[:top_n]
