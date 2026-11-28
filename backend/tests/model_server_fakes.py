"""Fake models and a loopback uvicorn server for the model-server tests (AUD-027).

The fakes plug into the real ``SentenceTransformerEmbeddingService`` and
``CrossEncoderReranker`` (their ``_model``), so the server's own code paths
(query instruction, dimension checks, admission control) are exercised without
loading torch.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import uvicorn
from fastapi import FastAPI

from app.model_server.host import ModelHost
from app.model_server.settings import ModelServerSettings
from app.rag.embeddings import HashEmbeddingService, SentenceTransformerEmbeddingService
from app.rag.reranker import CrossEncoderReranker

TOKEN = "t" * 16 + "0123456789abcdef"  # 32 characters, synthetic
EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"
RERANKER_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"


class FakeEncoder:
    """``SentenceTransformer.encode`` stand-in: hash vectors; records every batch."""

    def __init__(self, *, dimension: int = 384, release: threading.Event | None = None) -> None:
        self.calls: list[list[str]] = []
        self._hash = HashEmbeddingService(dimension=dimension)
        self._release = release

    def encode(self, texts: list[str], **_: Any) -> list[list[float]]:
        if self._release is not None:
            self._release.wait(timeout=5)
        self.calls.append(list(texts))
        return self._hash.embed_documents(list(texts))


class FakeCrossEncoder:
    """``CrossEncoder.predict`` stand-in: shared query words count as relevance."""

    def __init__(self) -> None:
        self.pairs: list[tuple[str, str]] = []

    def predict(self, pairs: list[tuple[str, str]], **_: Any) -> list[float]:
        self.pairs.extend(pairs)
        return [
            float(len(set(query.lower().split()) & set(passage.lower().split())))
            for query, passage in pairs
        ]


def settings(**overrides: Any) -> ModelServerSettings:
    values: dict[str, Any] = {
        "_env_file": None,
        "app_env": "test",
        "model_server_token": TOKEN,
        "rag_max_concurrent_inferences": 2,
        "rag_request_timeout_seconds": 0.2,
    }
    values.update(overrides)
    return ModelServerSettings(**values)


def fake_host(
    config: ModelServerSettings, *, encoder: FakeEncoder | None = None
) -> tuple[ModelHost, FakeEncoder, FakeCrossEncoder]:
    embeddings = SentenceTransformerEmbeddingService(
        config.embedding_model, dimension=config.embedding_dimension
    )
    reranker = CrossEncoderReranker(config.reranker_model)
    model = encoder or FakeEncoder(dimension=config.embedding_dimension)
    cross_encoder = FakeCrossEncoder()
    embeddings._model = model  # type: ignore[assignment]  # noqa: SLF001
    reranker._model = cross_encoder  # type: ignore[assignment]  # noqa: SLF001
    host = ModelHost(
        embeddings,
        reranker,
        max_concurrent=config.rag_max_concurrent_inferences,
        queue_timeout_seconds=config.rag_request_timeout_seconds,
    )
    return host, model, cross_encoder


@contextmanager
def serving(app: FastAPI) -> Iterator[str]:
    """Run ``app`` on an ephemeral 127.0.0.1 port; yield its base URL."""

    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=0, log_config=None, access_log=False)
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        if time.monotonic() > deadline or not thread.is_alive():
            raise RuntimeError("model server did not start")
        time.sleep(0.01)
    port = server.servers[0].sockets[0].getsockname()[1]
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=10)
