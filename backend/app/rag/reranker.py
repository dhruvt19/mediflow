"""Local cross-encoder reranker. Isolated from fusion and backends."""

from __future__ import annotations

from app.core.logging import get_logger

logger = get_logger(__name__)

DEFAULT_MAX_LENGTH = 512
DEFAULT_PASSAGE_CHARS = 1800


class CrossEncoderReranker:
    def __init__(
        self,
        model_name: str,
        *,
        max_length: int = DEFAULT_MAX_LENGTH,
        max_passage_chars: int = DEFAULT_PASSAGE_CHARS,
    ) -> None:
        self.model_name = model_name
        self._max_length = max_length
        self._max_passage_chars = max_passage_chars
        self._model = None

    def rerank(self, query: str, texts: list[str], *, top_n: int) -> list[tuple[int, float]]:
        if not texts:
            return []
        limited = texts[: max(top_n, 1)]
        pairs = [(query, _truncate(text, self._max_passage_chars)) for text in limited]
        model = self._load()
        scores = model.predict(pairs, show_progress_bar=False)
        ranked = sorted(
            ((index, float(score)) for index, score in enumerate(scores)),
            key=lambda item: (-item[1], item[0]),
        )
        return ranked[:top_n]

    def _load(self):  # noqa: ANN202 - sentence-transformers CrossEncoder
        if self._model is None:
            from sentence_transformers import CrossEncoder

            self._model = CrossEncoder(self.model_name, max_length=self._max_length)
            logger.info("Loaded reranker model %s", self.model_name)
        return self._model


def _truncate(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    return text[:max_chars]
