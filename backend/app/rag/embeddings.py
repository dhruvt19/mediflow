"""Embedding adapter. Model loading is lazy so Phase 1-4 tests stay fast."""

from __future__ import annotations

import hashlib

from app.core.exceptions import KnowledgeEmbeddingError
from app.core.logging import get_logger

logger = get_logger(__name__)

# BGE retrieval models expect this instruction on queries, not passages.
_BGE_QUERY_INSTRUCTION = "Represent this sentence for searching relevant passages: "


class SentenceTransformerEmbeddingService:
    """Local sentence-transformers embedding client.

    The model name is taken from configuration and is never silently
    substituted. Dimension is validated against the first encoded vector.
    """

    def __init__(
        self,
        model_name: str,
        *,
        dimension: int,
        query_instruction: str | None = None,
    ) -> None:
        self.model_name = model_name
        self.dimension = dimension
        self._query_instruction = (
            query_instruction
            if query_instruction is not None
            else (_BGE_QUERY_INSTRUCTION if "bge" in model_name.lower() else "")
        )
        self._model = None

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
        prepared = f"{self._query_instruction}{text}" if self._query_instruction else text
        model = self._load()
        try:
            vector = model.encode(
                prepared,
                show_progress_bar=False,
                normalize_embeddings=True,
            )
        except Exception as exc:
            raise KnowledgeEmbeddingError() from exc
        return self._validate_vector(vector)

    def _load(self):  # noqa: ANN202 - sentence-transformers SentenceTransformer
        if self._model is None:
            try:
                from sentence_transformers import SentenceTransformer
            except ImportError as exc:
                raise KnowledgeEmbeddingError() from exc
            try:
                self._model = SentenceTransformer(self.model_name)
            except Exception as exc:
                raise KnowledgeEmbeddingError() from exc
            logger.info("Loaded embedding model %s (dim=%s)", self.model_name, self.dimension)
        return self._model

    def _validate_matrix(self, vectors: object) -> list[list[float]]:
        rows = [self._validate_vector(row) for row in list(vectors)]
        return rows

    def _validate_vector(self, vector: object) -> list[float]:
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
