"""In-memory Qdrant/Elasticsearch stand-ins for unit tests.

Stage 3: both fakes are generation-scoped exactly like the real adapters.
Records are keyed by (generation, logical chunk), searches see one generation,
manifests are read back for validation, and generations are purged as a unit.
Fault switches let tests inject the failures the real backends can produce.
"""

from __future__ import annotations

from app.core.exceptions import KnowledgeBackendUnavailableError
from app.rag.fingerprints import chunk_content_sha256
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


class _GenerationStore:
    """Shared generation bookkeeping and fault switches for both fakes."""

    def __init__(self) -> None:
        #: (generation_id, chunk_id) -> chunk. ``None`` generation = pre-Stage-3.
        self._chunks: dict[tuple[str | None, str], DocumentChunk] = {}
        self.fail_search = False
        self.fail_upsert = False
        self.fail_manifest = False
        self.fail_delete = False
        #: Silently drop this many records from the next upsert (a lost write).
        self.drop_on_upsert = 0
        #: Store altered text on the next upsert (a corrupted write).
        self.corrupt_on_upsert = False
        #: Called once per upsert before writing; lets tests interleave events.
        self.before_upsert = None

    def _write(self, chunks: list[DocumentChunk], generation_id: str) -> list[DocumentChunk]:
        if self.before_upsert is not None:
            hook, self.before_upsert = self.before_upsert, None
            hook()
        if self.fail_upsert:
            raise KnowledgeBackendUnavailableError(f"{self.backend} down")
        written = list(chunks)
        if self.drop_on_upsert:
            written = written[: max(len(written) - self.drop_on_upsert, 0)]
            self.drop_on_upsert = 0
        if self.corrupt_on_upsert and written:
            first = written[0]
            written[0] = DocumentChunk(**{**_fields(first), "text": first.text + " [corrupted]"})
            self.corrupt_on_upsert = False
        for chunk in written:
            self._chunks[(generation_id, chunk.chunk_id)] = chunk
        return written

    def seed_unversioned(self, chunks: list[DocumentChunk]) -> None:
        for chunk in chunks:
            self._chunks[(None, chunk.chunk_id)] = chunk

    def generation_manifest(self, generation_id: str) -> dict[str, str]:
        if self.fail_manifest:
            raise KnowledgeBackendUnavailableError(f"{self.backend} down")
        return {
            chunk_id: chunk_content_sha256(chunk)
            for (generation, chunk_id), chunk in self._chunks.items()
            if generation == generation_id
        }

    def delete_generation(self, generation_id: str) -> None:
        if self.fail_delete:
            raise KnowledgeBackendUnavailableError(f"{self.backend} down")
        self._remove(lambda generation: generation == generation_id)

    def delete_unversioned(self) -> None:
        if self.fail_delete:
            raise KnowledgeBackendUnavailableError(f"{self.backend} down")
        self._remove(lambda generation: generation is None)

    def _remove(self, predicate) -> None:  # noqa: ANN001
        for key in [key for key in self._chunks if predicate(key[0])]:
            self._remove_key(key)

    def _remove_key(self, key: tuple[str | None, str]) -> None:
        del self._chunks[key]

    def generations(self) -> set[str | None]:
        return {generation for generation, _ in self._chunks}

    def chunks_in(self, generation_id: str | None) -> list[DocumentChunk]:
        return [
            chunk for (generation, _), chunk in self._chunks.items() if generation == generation_id
        ]

    def ensure_ready(self) -> None:
        return None

    def ensure_generation_schema(self) -> None:
        return None

    def recreate(self) -> None:
        for key in list(self._chunks):
            self._remove_key(key)

    def count(self) -> int:
        return len(self._chunks)

    def health(self) -> BackendHealth:
        return BackendHealth(
            name=self.backend,
            reachable=not self.fail_search,
            configured=True,
            initialized=True,
            detail="ok",
        )

    backend = "index"


def _fields(chunk: DocumentChunk) -> dict[str, object]:
    return {name: getattr(chunk, name) for name in DocumentChunk.__slots__}


class InMemorySemanticIndex(_GenerationStore):
    backend = "qdrant"

    def __init__(self, *, name: str = "test_qdrant") -> None:
        super().__init__()
        self.collection_name = name
        self._vectors: dict[tuple[str | None, str], list[float]] = {}

    @property
    def _points(self) -> dict[tuple[str | None, str], tuple[DocumentChunk, list[float]]]:
        return {key: (chunk, self._vectors[key]) for key, chunk in self._chunks.items()}

    def upsert(
        self, chunks: list[DocumentChunk], vectors: list[list[float]], *, generation_id: str
    ) -> int:
        if len(chunks) != len(vectors):
            raise ValueError("chunks and vectors must have the same length")
        by_id = {chunk.chunk_id: vector for chunk, vector in zip(chunks, vectors, strict=True)}
        written = self._write(chunks, generation_id)
        for chunk in written:
            self._vectors[(generation_id, chunk.chunk_id)] = by_id[chunk.chunk_id]
        return len(chunks)

    def seed_unversioned(self, chunks: list[DocumentChunk], vectors: list[list[float]]) -> None:  # type: ignore[override]
        super().seed_unversioned(chunks)
        for chunk, vector in zip(chunks, vectors, strict=True):
            self._vectors[(None, chunk.chunk_id)] = vector

    def _remove_key(self, key: tuple[str | None, str]) -> None:
        super()._remove_key(key)
        self._vectors.pop(key, None)

    def search(
        self,
        vector: list[float],
        *,
        top_k: int,
        filters: RetrievalFilters,
        generation_id: str,
    ) -> list[RetrievedCandidate]:
        if self.fail_search:
            raise KnowledgeBackendUnavailableError("qdrant down")
        scored: list[tuple[float, DocumentChunk]] = []
        for (generation, _), chunk in self._chunks.items():
            if generation != generation_id or not _matches(chunk, filters):
                continue
            scored.append((_cosine(vector, self._vectors[(generation, chunk.chunk_id)]), chunk))
        scored.sort(key=lambda item: (-item[0], item[1].chunk_id))
        return [
            RetrievedCandidate(chunk=chunk, score=score, rank=rank, backend="qdrant")
            for rank, (score, chunk) in enumerate(scored[:top_k], start=1)
        ]


class InMemoryLexicalIndex(_GenerationStore):
    backend = "elasticsearch"

    def __init__(self, *, name: str = "test_es") -> None:
        super().__init__()
        self.index_name = name

    @property
    def _docs(self) -> dict[tuple[str | None, str], DocumentChunk]:
        return dict(self._chunks)

    def upsert(self, chunks: list[DocumentChunk], *, generation_id: str) -> int:
        self._write(chunks, generation_id)
        return len(chunks)

    def search(
        self,
        query: str,
        *,
        top_k: int,
        filters: RetrievalFilters,
        generation_id: str,
    ) -> list[RetrievedCandidate]:
        if self.fail_search:
            raise KnowledgeBackendUnavailableError("elasticsearch down")
        tokens = set(query.lower().split())
        scored: list[tuple[float, DocumentChunk]] = []
        for (generation, _), chunk in self._chunks.items():
            if generation != generation_id or not _matches(chunk, filters):
                continue
            haystack = f"{chunk.text} {chunk.title} {chunk.section}".lower()
            score = float(sum(1 for token in tokens if token in haystack))
            if score <= 0:
                continue
            scored.append((score, chunk))
        scored.sort(key=lambda item: (-item[0], item[1].chunk_id))
        return [
            RetrievedCandidate(chunk=chunk, score=score, rank=rank, backend="elasticsearch")
            for rank, (score, chunk) in enumerate(scored[:top_k], start=1)
        ]


class IdentityReranker:
    model_name = "identity-reranker-test"

    def rerank(self, query: str, texts: list[str], *, top_n: int) -> list[tuple[int, float]]:
        _ = query
        scores = [(index, float(len(texts) - index)) for index in range(len(texts))]
        return scores[:top_n]
