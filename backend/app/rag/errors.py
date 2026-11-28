"""Typed retrieval errors that refine the knowledge errors in ``app.core.exceptions``.

Each one subclasses an existing knowledge error, so every caller that already
handles that family (the knowledge agent, the workflow graph, the API error
handler) keeps working, while logs and API clients get a precise error code.
"""

from __future__ import annotations

from app.core.exceptions import KnowledgeBackendUnavailableError, KnowledgeNotInitializedError

#: Message when no model slot frees up within the request timeout (AUD-027).
MODELS_BUSY = "The knowledge models are busy; try again shortly."


class KnowledgeModelsBusyError(KnowledgeBackendUnavailableError):
    """The model-serving tier is overloaded (AUD-027): a retryable 503.

    ``retry_after`` (seconds) is forwarded by the API as a ``Retry-After``
    header, like the LLM provider's busy errors.
    """

    def __init__(self, message: str = MODELS_BUSY, *, retry_after: int | None = None) -> None:
        super().__init__(message)
        if retry_after is not None:
            self.retry_after = retry_after


class KnowledgeEmbeddingModelMismatchError(KnowledgeNotInitializedError):
    """The live generation was written by a different embedding model (AUD-051, AI-21).

    Its vectors live in another embedding space, so a query vector from the
    configured model would return confidently wrong neighbours, even when the
    dimensions agree. The knowledge base has to be re-ingested with the
    configured model (``python -m app.rag.cli ingest``) before it can be queried.
    """

    error_code = "knowledge_embedding_model_mismatch"

    def __init__(
        self,
        message: str = (
            "The knowledge index was built with a different embedding model than the "
            "one configured; re-ingest the knowledge base before querying it."
        ),
    ) -> None:
        super().__init__(message)
