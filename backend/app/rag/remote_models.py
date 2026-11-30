"""Client adapters for the model-serving tier (AUD-027).

``RemoteEmbeddingService`` and ``RemoteReranker`` implement the same interfaces
as the in-process models (``EmbeddingClient`` and ``RerankerClient`` in
``app.rag.contracts``), so the retriever and ingestion cannot tell them apart.
Both share one pooled ``ModelServerClient``.

Failure mapping, as seen by the API's callers:

* transport errors, timeouts, 5xx, an unusable token and malformed responses
  are ``KnowledgeBackendUnavailableError`` (503), like a Qdrant outage;
* 503 from the server (overload, still loading) is ``KnowledgeModelsBusyError``,
  a 503 that forwards the server's ``Retry-After``;
* an answer from a different model, or with the wrong dimension or count, is
  refused: vectors from another model would silently corrupt retrieval.

Request text (queries can contain patient context) is never logged; log lines
carry the route, status and latency only.
"""

from __future__ import annotations

import json
import time
from typing import TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from app.core.exceptions import KnowledgeBackendUnavailableError, KnowledgeEmbeddingError
from app.core.logging import get_logger
from app.model_server.schemas import EmbeddingKind, EmbedResponse, RerankResponse
from app.rag.errors import KnowledgeModelsBusyError
from app.rag.reranker import DEFAULT_PASSAGE_CHARS, rank_scores, truncate_passage

logger = get_logger(__name__)

ResponseT = TypeVar("ResponseT", bound=BaseModel)

#: Documents per embed request; ingestion already sends batches of this size.
REMOTE_EMBED_BATCH_SIZE = 32
#: Pooled connections to the model server, shared by both adapters.
DEFAULT_MAX_CONNECTIONS = 32
_UNAVAILABLE = "The knowledge model server is unavailable."


class ModelServerClient:
    """A pooled, authenticated HTTP client for the model server."""

    def __init__(
        self,
        base_url: str,
        *,
        token: str,
        timeout_seconds: float,
        max_connections: int = DEFAULT_MAX_CONNECTIONS,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self._client = httpx.Client(
            base_url=base_url.rstrip("/"),
            headers=headers,
            timeout=httpx.Timeout(timeout_seconds),
            limits=httpx.Limits(
                max_connections=max_connections, max_keepalive_connections=max_connections
            ),
            # Internal traffic: never through an environment-configured proxy.
            trust_env=False,
            follow_redirects=False,
            transport=transport,
        )

    def post(
        self, path: str, payload: dict[str, object], response_type: type[ResponseT]
    ) -> ResponseT:
        """POST ``payload`` and validate the reply against ``response_type``."""

        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        started = time.perf_counter()
        try:
            response = self._client.post(path, content=body)
        except httpx.TimeoutException as exc:
            self._log(path, "timeout", started)
            raise KnowledgeBackendUnavailableError("The knowledge model server timed out.") from exc
        except httpx.HTTPError as exc:
            self._log(path, "unreachable", started)
            raise KnowledgeBackendUnavailableError(_UNAVAILABLE) from exc
        self._raise_for_status(path, response, started)
        try:
            return response_type.model_validate_json(response.content)
        except ValidationError as exc:
            self._log(path, "invalid_response", started, status=response.status_code)
            raise KnowledgeBackendUnavailableError(
                "The knowledge model server returned an invalid response."
            ) from exc

    def close(self) -> None:
        self._client.close()

    def _raise_for_status(self, path: str, response: httpx.Response, started: float) -> None:
        code = response.status_code
        if code == httpx.codes.OK:
            return
        if code == httpx.codes.SERVICE_UNAVAILABLE:
            self._log(path, "busy", started, status=code)
            loading = _error_code(response) == "models_loading"
            raise KnowledgeModelsBusyError(
                "The knowledge models are still loading; try again shortly."
                if loading
                else "The knowledge models are busy; try again shortly.",
                retry_after=_retry_after(response),
            )
        if code in (httpx.codes.UNAUTHORIZED, httpx.codes.FORBIDDEN):
            # A deployment error (wrong or missing MODEL_SERVER_TOKEN), not an outage.
            logger.error(
                "The model server refused the API's credentials",
                extra={"event": "model_server.unauthorized", "route": path, "http_status": code},
            )
            raise KnowledgeBackendUnavailableError(_UNAVAILABLE)
        self._log(path, "rejected" if code < 500 else "failed", started, status=code)
        raise KnowledgeBackendUnavailableError(_UNAVAILABLE)

    @staticmethod
    def _log(path: str, outcome: str, started: float, *, status: int | None = None) -> None:
        extra: dict[str, object] = {
            "event": "model_server.call_failed",
            "route": path,
            "outcome": outcome,
            "duration_ms": round((time.perf_counter() - started) * 1000, 1),
        }
        if status is not None:
            extra["http_status"] = status
        logger.warning("Model server call failed", extra=extra)


class RemoteEmbeddingService:
    """``EmbeddingClient`` backed by ``POST /v1/embed``."""

    def __init__(
        self,
        client: ModelServerClient,
        *,
        model_name: str,
        dimension: int,
        batch_size: int = REMOTE_EMBED_BATCH_SIZE,
    ) -> None:
        if batch_size < 1:
            raise ValueError("batch_size must be >= 1")
        self.model_name = model_name
        self.dimension = dimension
        self._client = client
        self._batch_size = batch_size

    def embed_query(self, text: str) -> list[float]:
        return self._embed([text], "query")[0]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self._batch_size):
            vectors.extend(self._embed(texts[start : start + self._batch_size], "document"))
        return vectors

    def _embed(self, texts: list[str], kind: EmbeddingKind) -> list[list[float]]:
        response = self._client.post("/v1/embed", {"texts": texts, "kind": kind}, EmbedResponse)
        if response.model != self.model_name:
            logger.error(
                "The model server serves another embedding model than configured",
                extra={"event": "model_server.embedding_model_mismatch", "model": self.model_name},
            )
            raise KnowledgeEmbeddingError(
                "The model server serves a different embedding model than configured."
            )
        if (
            response.dimension != self.dimension
            or len(response.vectors) != len(texts)
            or any(len(vector) != self.dimension for vector in response.vectors)
        ):
            raise KnowledgeEmbeddingError()
        return [list(vector) for vector in response.vectors]


class RemoteReranker:
    """``RerankerClient`` backed by ``POST /v1/rerank``; ranking stays client-side."""

    def __init__(
        self,
        client: ModelServerClient,
        *,
        model_name: str,
        max_passage_chars: int = DEFAULT_PASSAGE_CHARS,
    ) -> None:
        self.model_name = model_name
        self._client = client
        self._max_passage_chars = max_passage_chars

    def rerank(self, query: str, texts: list[str], *, top_n: int) -> list[tuple[int, float]]:
        if not texts:
            return []
        passages = [
            truncate_passage(text, self._max_passage_chars) for text in texts[: max(top_n, 1)]
        ]
        response = self._client.post(
            "/v1/rerank", {"query": query, "passages": passages}, RerankResponse
        )
        if response.model != self.model_name:
            # The relevance cut-off (RAG_MIN_RERANK_SCORE) is calibrated for one model.
            logger.error(
                "The model server serves another reranker model than configured",
                extra={"event": "model_server.reranker_model_mismatch", "model": self.model_name},
            )
            raise KnowledgeBackendUnavailableError(
                "The model server serves a different reranker model than configured."
            )
        if len(response.scores) != len(passages):
            raise KnowledgeBackendUnavailableError(
                "The knowledge model server returned an invalid response."
            )
        return rank_scores(response.scores, top_n=top_n)


def _retry_after(response: httpx.Response) -> int | None:
    value = response.headers.get("Retry-After", "")
    return int(value) if value.isdigit() and 0 < int(value) <= 3600 else None


def _error_code(response: httpx.Response) -> str | None:
    try:
        body = response.json()
    except ValueError:
        return None
    code = body.get("error_code") if isinstance(body, dict) else None
    return code if isinstance(code, str) else None
