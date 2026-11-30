"""The models the server hosts, their readiness and their admission control.

Each model has its own ``InferenceLimiter`` bulkhead (``app/rag/inference.py``):
at most ``RAG_MAX_CONCURRENT_INFERENCES`` calls run at once and a call that
cannot start within ``RAG_REQUEST_TIMEOUT_SECONDS`` is refused as overload
(the HTTP layer answers 503 with ``Retry-After``). The wrapped services are
built without their own limiter, so admission happens exactly once, here.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from enum import StrEnum

from app.core.logging import get_logger
from app.model_server.schemas import EmbeddingKind
from app.model_server.settings import ModelServerSettings
from app.rag.embeddings import SentenceTransformerEmbeddingService
from app.rag.inference import InferenceLimiter
from app.rag.reranker import CrossEncoderReranker

logger = get_logger(__name__)

#: Fixed, synthetic warm-up input: the first real request must not pay for lazy init.
_WARM_UP_TEXT = "hand hygiene before patient contact"


class ModelState(StrEnum):
    LOADING = "loading"
    READY = "ready"
    FAILED = "failed"


class ModelsNotReadyError(Exception):
    """The models are still loading, or failed to load."""

    def __init__(self, state: ModelState) -> None:
        super().__init__(f"models are {state.value}")
        self.state = state


class ModelsBusyError(Exception):
    """No inference slot became free within the queue timeout."""


class ModelInferenceError(Exception):
    """A model failed on an admitted request (logged by type only)."""


class ModelHost:
    """Owns the embedding model and the cross-encoder behind bounded admission."""

    def __init__(
        self,
        embeddings: SentenceTransformerEmbeddingService,
        reranker: CrossEncoderReranker,
        *,
        max_concurrent: int,
        queue_timeout_seconds: float,
    ) -> None:
        self._embeddings = embeddings
        self._reranker = reranker
        self._embed_slots = InferenceLimiter(max_concurrent, queue_timeout=queue_timeout_seconds)
        self._rerank_slots = InferenceLimiter(max_concurrent, queue_timeout=queue_timeout_seconds)
        self._state = ModelState.LOADING
        self._state_lock = threading.Lock()

    @classmethod
    def from_settings(cls, settings: ModelServerSettings) -> ModelHost:
        embeddings = SentenceTransformerEmbeddingService(
            settings.embedding_model,
            dimension=settings.embedding_dimension,
            query_cache_size=settings.rag_query_embedding_cache_size,
            revision=settings.embedding_model_revision,
            local_files_only=settings.rag_models_local_files_only,
        )
        reranker = CrossEncoderReranker(
            settings.reranker_model,
            revision=settings.reranker_model_revision,
            local_files_only=settings.rag_models_local_files_only,
        )
        return cls(
            embeddings,
            reranker,
            max_concurrent=settings.rag_max_concurrent_inferences,
            queue_timeout_seconds=settings.rag_request_timeout_seconds,
        )

    @property
    def state(self) -> ModelState:
        with self._state_lock:
            return self._state

    @property
    def embedding_model(self) -> str:
        return self._embeddings.model_name

    @property
    def embedding_dimension(self) -> int:
        return self._embeddings.dimension

    @property
    def reranker_model(self) -> str:
        return self._reranker.model_name

    def load(self) -> ModelState:
        """Load and warm up both models; blocking. Returns the resulting state."""

        try:
            self._embeddings.load()
            self._embeddings.embed_documents([_WARM_UP_TEXT])
            self._reranker.load()
            self._reranker.score(_WARM_UP_TEXT, [_WARM_UP_TEXT])
        except Exception as exc:  # noqa: BLE001 - reported through readiness  # pylint: disable=broad-exception-caught
            logger.error(
                "Model server could not load its models",
                extra={"event": "model_server.load_failed", "error_type": type(exc).__name__},
            )
            return self._set_state(ModelState.FAILED)
        logger.info(
            "Model server ready",
            extra={"event": "model_server.ready", "model": self.embedding_model},
        )
        return self._set_state(ModelState.READY)

    def start_loading(self) -> threading.Thread:
        """Load in the background, so liveness answers while the models load."""

        thread = threading.Thread(target=self.load, name="model-server-load", daemon=True)
        thread.start()
        return thread

    def embed(self, texts: list[str], kind: EmbeddingKind) -> list[list[float]]:
        self._require_ready()
        with self._admitted(self._embed_slots), self._inference("embed"):
            if kind == "query":
                return self._embeddings.embed_queries(texts)
            return self._embeddings.embed_documents(texts)

    def rerank(self, query: str, passages: list[str]) -> list[float]:
        self._require_ready()
        with self._admitted(self._rerank_slots), self._inference("rerank"):
            return self._reranker.score(query, passages)

    def _require_ready(self) -> None:
        state = self.state
        if state is not ModelState.READY:
            raise ModelsNotReadyError(state)

    @staticmethod
    @contextmanager
    def _admitted(slots: InferenceLimiter) -> Iterator[None]:
        admitted = False
        try:
            with slots.slot():
                admitted = True
                yield
        except TimeoutError as exc:
            if admitted:  # raised by the inference itself, not by admission
                raise
            raise ModelsBusyError() from exc

    @staticmethod
    @contextmanager
    def _inference(operation: str) -> Iterator[None]:
        try:
            yield
        except Exception as exc:
            logger.error(
                "Model inference failed",
                extra={
                    "event": "model_server.inference_failed",
                    "operation": operation,
                    "error_type": type(exc).__name__,
                },
            )
            raise ModelInferenceError() from exc

    def _set_state(self, state: ModelState) -> ModelState:
        with self._state_lock:
            self._state = state
        return state
