"""Embedding adapter. Model loading is lazy so Phase 1-4 tests stay fast."""

from __future__ import annotations

import hashlib
import threading
from collections.abc import Iterable
from typing import TYPE_CHECKING, Any

from app.core.exceptions import KnowledgeEmbeddingError
from app.core.logging import get_logger
from app.rag.errors import MODELS_BUSY, KnowledgeModelsBusyError
from app.rag.inference import InferenceLimiter, LruCache

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer

logger = get_logger(__name__)

__all__ = ["MODELS_BUSY", "HashEmbeddingService", "SentenceTransformerEmbeddingService"]

# BGE retrieval models expect this instruction on queries, not passages.
_BGE_QUERY_INSTRUCTION = "Represent this sentence for searching relevant passages: "


class SentenceTransformerEmbeddingService:
    """Local sentence-transformers embedding client.

    The model name is taken from configuration and is never silently
    substituted. Dimension is validated against every encoded vector.
    ``revision`` pins the exact Hugging Face commit and ``local_files_only``
    forbids any download (AUD-051, AI-21); both come from settings.
    """

    def __init__(
        self,
        model_name: str,
        *,
        dimension: int,
        query_instruction: str | None = None,
        max_concurrent: int = 0,
        query_cache_size: int = 0,
        timeout_seconds: float | None = None,
        revision: str | None = None,
        local_files_only: bool = False,
    ) -> None:
        self.model_name = model_name
        self.dimension = dimension
        self.revision = revision
        self._local_files_only = local_files_only
        self._query_instruction = (
            query_instruction
            if query_instruction is not None
            else (_BGE_QUERY_INSTRUCTION if "bge" in model_name.lower() else "")
        )
        self._model: SentenceTransformer | None = None
        self._load_lock = threading.Lock()
        #: AUD-027: bounded concurrent inference; see app/rag/inference.py.
        self._limiter = InferenceLimiter(max_concurrent, queue_timeout=timeout_seconds)
        self._query_cache: LruCache[str, tuple[float, ...]] = LruCache(query_cache_size)

    def load(self) -> None:
        """Load the model now (the model server warms up before reporting ready)."""

        self._load()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        model = self._load()
        try:
            vectors = model.encode(
                texts,
                batch_size=32,
                show_progress_bar=False,
                normalize_embeddings=True,
            )
        except Exception as exc:
            raise KnowledgeEmbeddingError() from exc
        return self._validate_matrix(vectors)

    def embed_query(self, text: str) -> list[float]:
        return self.embed_queries([text])[0]

    def embed_queries(self, texts: list[str]) -> list[list[float]]:
        """Embed search queries: cached ones are reused, the rest encoded in one batch."""

        if not texts:
            return []
        prepared = [self._prepare_query(text) for text in texts]
        vectors: list[list[float] | None] = []
        for item in prepared:
            cached = self._query_cache.get(item)
            vectors.append(list(cached) if cached is not None else None)
        missing = [index for index, vector in enumerate(vectors) if vector is None]
        if missing:
            # Load first, outside the slot timeout: a cold start takes far longer than
            # one inference and must not be reported as overload.
            self._load()
            try:
                with self._limiter.slot():
                    encoded = self._encode_batch([prepared[index] for index in missing])
            except TimeoutError as exc:
                # Overloaded, not broken: a retryable 503 rather than a 500.
                raise KnowledgeModelsBusyError() from exc
            for index, vector in zip(missing, encoded, strict=True):
                self._query_cache.put(prepared[index], tuple(vector))
                vectors[index] = vector
        return [vector for vector in vectors if vector is not None]

    def _prepare_query(self, text: str) -> str:
        return f"{self._query_instruction}{text}" if self._query_instruction else text

    def _encode_batch(self, texts: list[str]) -> list[list[float]]:
        model = self._load()
        try:
            vectors = model.encode(texts, show_progress_bar=False, normalize_embeddings=True)
        except Exception as exc:
            raise KnowledgeEmbeddingError() from exc
        return self._validate_matrix(vectors)

    def _load(self) -> SentenceTransformer:
        model = self._model
        if model is None:
            with self._load_lock:
                model = self._model
                if model is None:
                    try:
                        from sentence_transformers import SentenceTransformer
                    except ImportError as exc:
                        raise KnowledgeEmbeddingError() from exc
                    try:
                        model = self._model = SentenceTransformer(
                            self.model_name,
                            revision=self.revision,
                            local_files_only=self._local_files_only,
                        )
                    except Exception as exc:
                        raise KnowledgeEmbeddingError() from exc
                    logger.info(
                        "Loaded embedding model %s (dim=%s, revision=%s)",
                        self.model_name,
                        self.dimension,
                        self.revision or "unpinned",
                        extra={"event": "rag.embedding_model.loaded", "model": self.model_name},
                    )
        return model

    def _validate_matrix(self, vectors: Iterable[Any]) -> list[list[float]]:
        rows = [self._validate_vector(row) for row in list(vectors)]
        return rows

    def _validate_vector(self, vector: Iterable[Any]) -> list[float]:
        values = [float(item) for item in list(vector)]
        if len(values) != self.dimension:
            raise KnowledgeEmbeddingError()
        return values


class HashEmbeddingService:
    """Deterministic bag-of-words dense vectors for tests.

    Not used for evaluation. Shared tokens land in the same dimensions so
    plumbing tests can exercise semantic search without loading a model.
    """

    def __init__(self, *, dimension: int = 384, model_name: str = "hash-embedding-test") -> None:
        self.model_name = model_name
        self.dimension = dimension

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self.embed_query(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        vector = [0.0] * self.dimension
        for token in _tokenize(text):
            vector[_stable_bucket(token, self.dimension)] += 1.0
        return _l2_normalize(vector)


def _tokenize(text: str) -> list[str]:
    return [
        part for part in "".join(ch.lower() if ch.isalnum() else " " for ch in text).split() if part
    ]


def _stable_bucket(token: str, dimension: int) -> int:
    digest = hashlib.sha256(token.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") % dimension


def _l2_normalize(vector: list[float]) -> list[float]:
    norm = sum(value * value for value in vector) ** 0.5
    if norm == 0:
        return vector
    return [value / norm for value in vector]
