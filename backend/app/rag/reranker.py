"""Local cross-encoder reranker. Isolated from fusion and backends.

Passage length (AUD-051, AI-20): the character cap equals the chunker's
maximum chunk size (``app.rag.chunking.MAX_CHARS``), so the reranker never cuts
a chunk the chunker produced. The only truncation left is the model's own
512-token input limit (``max_length``), applied by its tokenizer to the
query/passage pair: a passage longer than about 450 tokens loses its tail
there, exactly as the model was trained to handle. The cap remains as a guard
for callers that pass text from elsewhere.
"""

from __future__ import annotations

import threading
from collections.abc import Sequence
from typing import TYPE_CHECKING

from app.core.logging import get_logger
from app.rag.chunking import MAX_CHARS
from app.rag.errors import KnowledgeModelsBusyError
from app.rag.inference import InferenceLimiter

if TYPE_CHECKING:
    from sentence_transformers import CrossEncoder

logger = get_logger(__name__)

#: The cross-encoder's input limit in tokens (query and passage together).
DEFAULT_MAX_LENGTH = 512
#: Characters of a passage handed to the cross-encoder: the largest chunk.
DEFAULT_PASSAGE_CHARS = MAX_CHARS


class CrossEncoderReranker:
    def __init__(
        self,
        model_name: str,
        *,
        max_length: int = DEFAULT_MAX_LENGTH,
        max_passage_chars: int = DEFAULT_PASSAGE_CHARS,
        max_concurrent: int = 0,
        timeout_seconds: float | None = None,
        revision: str | None = None,
        local_files_only: bool = False,
    ) -> None:
        self.model_name = model_name
        self.revision = revision
        self._local_files_only = local_files_only
        self._max_length = max_length
        self._max_passage_chars = max_passage_chars
        self._model: CrossEncoder | None = None
        self._load_lock = threading.Lock()
        #: AUD-027: bounded concurrent inference; see app/rag/inference.py.
        self._limiter = InferenceLimiter(max_concurrent, queue_timeout=timeout_seconds)

    def load(self) -> None:
        """Load the model now (the model server warms up before reporting ready)."""

        self._load()

    def rerank(self, query: str, texts: list[str], *, top_n: int) -> list[tuple[int, float]]:
        if not texts:
            return []
        scores = self.score(query, texts[: max(top_n, 1)])
        return rank_scores(scores, top_n=top_n)

    def score(self, query: str, texts: Sequence[str]) -> list[float]:
        """Relevance score of every text for ``query``, in input order."""

        if not texts:
            return []
        pairs = [(query, truncate_passage(text, self._max_passage_chars)) for text in texts]
        self._load()  # cold start outside the slot timeout (see embeddings)
        try:
            with self._limiter.slot():
                return self._score_pairs(pairs)
        except TimeoutError as exc:
            raise KnowledgeModelsBusyError() from exc

    def _score_pairs(self, pairs: list[tuple[str, str]]) -> list[float]:
        scores = self._load().predict(pairs, show_progress_bar=False)
        return [float(score) for score in scores]

    def _load(self) -> CrossEncoder:
        model = self._model
        if model is None:
            with self._load_lock:
                model = self._model
                if model is None:
                    from sentence_transformers import CrossEncoder

                    model = self._model = CrossEncoder(
                        self.model_name,
                        max_length=self._max_length,
                        revision=self.revision,
                        local_files_only=self._local_files_only,
                    )
                    logger.info(
                        "Loaded reranker model %s (revision=%s)",
                        self.model_name,
                        self.revision or "unpinned",
                        extra={"event": "rag.reranker_model.loaded", "model": self.model_name},
                    )
        return model


def rank_scores(scores: Sequence[float], *, top_n: int) -> list[tuple[int, float]]:
    """``(index, score)`` best first, ties by input order, at most ``top_n``."""

    ranked = sorted(
        ((index, float(score)) for index, score in enumerate(scores)),
        key=lambda item: (-item[1], item[0]),
    )
    return ranked[:top_n]


def truncate_passage(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    return text[:max_chars]
