"""AUD-027: API-side adapters for the model-serving tier.

Failure mapping and response validation run against ``httpx.MockTransport``;
the round trip runs against the real model-server app on a loopback port, with
fake models, through the production retriever.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from unittest.mock import Mock

import httpx
import pytest

from app.core.config import Settings
from app.core.exceptions import KnowledgeBackendUnavailableError, KnowledgeEmbeddingError
from app.model_server.app import create_app
from app.rag import runtime
from app.rag.errors import KnowledgeModelsBusyError
from app.rag.hybrid import HybridRetriever
from app.rag.ingestion import IngestionService
from app.rag.models import SourceDocument
from app.rag.remote_models import ModelServerClient, RemoteEmbeddingService, RemoteReranker
from app.rag.reranker import DEFAULT_PASSAGE_CHARS
from app.rag.retrievers import LexicalRetriever, SemanticRetriever
from tests.model_server_fakes import (
    EMBEDDING_MODEL,
    RERANKER_MODEL,
    TOKEN,
    fake_host,
    serving,
    settings,
)
from tests.rag_fakes import InMemoryLexicalIndex, InMemorySemanticIndex

Handler = Callable[[httpx.Request], httpx.Response]


def _client(handler: Handler) -> ModelServerClient:
    return ModelServerClient(
        "http://models:8090/",
        token=TOKEN,
        timeout_seconds=2,
        transport=httpx.MockTransport(handler),
    )


def _embedder(handler: Handler, *, dimension: int = 3) -> RemoteEmbeddingService:
    return RemoteEmbeddingService(_client(handler), model_name=EMBEDDING_MODEL, dimension=dimension)


def _vectors_reply(request: httpx.Request) -> httpx.Response:
    texts = json.loads(request.content)["texts"]
    return httpx.Response(
        200,
        json={"model": EMBEDDING_MODEL, "dimension": 3, "vectors": [[0.1, 0.2, 0.3]] * len(texts)},
    )


# --- requests ---------------------------------------------------------------------------


def test_requests_carry_the_token_and_documents_are_batched() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return _vectors_reply(request)

    embedder = _embedder(handler)

    assert embedder.embed_query("fever") == [0.1, 0.2, 0.3]
    assert len(embedder.embed_documents([f"chunk {i}" for i in range(70)])) == 70

    assert [json.loads(r.content)["kind"] for r in seen] == [
        "query",
        "document",
        "document",
        "document",
    ]
    assert [len(json.loads(r.content)["texts"]) for r in seen[1:]] == [32, 32, 6]
    assert all(r.headers["Authorization"] == f"Bearer {TOKEN}" for r in seen)
    assert all(r.url.path == "/v1/embed" for r in seen)


def test_an_empty_document_list_makes_no_request() -> None:
    embedder = _embedder(lambda request: pytest.fail("no request expected"))

    assert embedder.embed_documents([]) == []


# --- failure mapping ------------------------------------------------------------------


def _raise(error: Exception) -> Handler:
    def handler(request: httpx.Request) -> httpx.Response:
        raise error

    return handler


@pytest.mark.parametrize(
    "handler",
    [
        _raise(httpx.ConnectError("refused")),
        _raise(httpx.ReadTimeout("slow")),
        _raise(httpx.PoolTimeout("pool exhausted")),
        lambda request: httpx.Response(500, json={"error_code": "inference_failed"}),
        lambda request: httpx.Response(502),
        lambda request: httpx.Response(401, json={"error_code": "unauthorized"}),
        lambda request: httpx.Response(413, json={"error_code": "request_too_large"}),
        lambda request: httpx.Response(200, content=b"not json"),
        lambda request: httpx.Response(200, json={"model": EMBEDDING_MODEL}),
        lambda request: httpx.Response(
            200, content=b'{"model": "m", "dimension": 3, "vectors": [[NaN, 0, 0]]}'
        ),
    ],
)
def test_outages_and_malformed_replies_are_retryable_503s(handler: Handler) -> None:
    with pytest.raises(KnowledgeBackendUnavailableError) as failure:
        _embedder(handler).embed_query("fever")

    assert failure.value.status_code == 503


def test_overload_forwards_the_servers_retry_after() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error_code": "models_busy"}, headers={"Retry-After": "2"})

    with pytest.raises(KnowledgeModelsBusyError) as busy:
        _embedder(handler).embed_query("fever")

    assert busy.value.status_code == 503
    assert busy.value.retry_after == 2  # the API's error handler sends it as Retry-After


def test_a_loading_server_is_reported_as_loading() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            503, json={"error_code": "models_loading"}, headers={"Retry-After": "x"}
        )

    with pytest.raises(KnowledgeModelsBusyError, match="loading") as busy:
        _embedder(handler).embed_query("fever")
    assert not hasattr(busy.value, "retry_after")  # an unusable header is dropped


@pytest.mark.parametrize(
    "reply",
    [
        {"model": "BAAI/bge-base-en-v1.5", "dimension": 3, "vectors": [[0.1, 0.2, 0.3]]},
        {"model": EMBEDDING_MODEL, "dimension": 4, "vectors": [[0.1, 0.2, 0.3, 0.4]]},
        {"model": EMBEDDING_MODEL, "dimension": 3, "vectors": [[0.1, 0.2]]},
        {"model": EMBEDDING_MODEL, "dimension": 3, "vectors": []},
    ],
)
def test_vectors_from_another_model_or_shape_are_refused(reply: dict[str, object]) -> None:
    with pytest.raises(KnowledgeEmbeddingError):
        _embedder(lambda request: httpx.Response(200, json=reply)).embed_query("fever")


# --- reranker -------------------------------------------------------------------------


def test_the_remote_reranker_truncates_like_the_local_one_and_ranks_client_side() -> None:
    sent: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        sent.append(payload)
        return httpx.Response(
            200,
            json={"model": RERANKER_MODEL, "scores": [0.5, 2.0, 2.0][: len(payload["passages"])]},
        )

    reranker = RemoteReranker(_client(handler), model_name=RERANKER_MODEL)
    long_passage = "z" * (DEFAULT_PASSAGE_CHARS + 100)

    assert reranker.rerank("q", ["a", long_passage, "c", "never sent"], top_n=3) == [
        (1, 2.0),
        (2, 2.0),
        (0, 0.5),
    ]
    passages = sent[0]["passages"]
    assert isinstance(passages, list)
    assert len(passages) == 3 and len(passages[1]) == DEFAULT_PASSAGE_CHARS


@pytest.mark.parametrize(
    "reply",
    [
        {"model": "another/reranker", "scores": [1.0]},
        {"model": RERANKER_MODEL, "scores": [1.0, 2.0]},
    ],
)
def test_the_reranker_refuses_another_model_or_a_wrong_count(reply: dict[str, object]) -> None:
    reranker = RemoteReranker(
        _client(lambda request: httpx.Response(200, json=reply)), model_name=RERANKER_MODEL
    )

    with pytest.raises(KnowledgeBackendUnavailableError):
        reranker.rerank("q", ["only one"], top_n=1)


# --- runtime wiring ---------------------------------------------------------------------


def test_the_runtime_uses_the_model_server_when_configured(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    for name in ("QdrantClient", "Elasticsearch", "QdrantRepository", "ElasticsearchRepository"):
        monkeypatch.setattr(runtime, name, Mock())
    for name in ("SentenceTransformerEmbeddingService", "CrossEncoderReranker"):
        monkeypatch.setattr(runtime, name, Mock(side_effect=AssertionError("no local models")))
    config = Settings(
        _env_file=None,
        app_env="test",
        model_server_url="http://models:8090",
        model_server_token=TOKEN,
    )

    rag = runtime.RagRuntime.create(config)

    assert isinstance(rag.embeddings, RemoteEmbeddingService)
    assert isinstance(rag.reranker, RemoteReranker)
    assert rag.embeddings.model_name == config.embedding_model
    rag.close()  # closes the pooled HTTP client too


# --- round trip ---------------------------------------------------------------------------


def _document() -> SourceDocument:
    return SourceDocument(
        document_id="contact-isolation-sop",
        title="Contact Isolation SOP",
        source="synthetic-hospital-knowledge",
        document_type="sop",
        version="1.0",
        effective_date="2026-03-01",
        category="infection-control",
        department="infection-control",
        tags=("isolation",),
        text=(
            "## PPE\n\nGown and gloves before entering a contact isolation room.\n\n"
            "## Cleaning\n\nRequest sporicidal cleaning after discharge.\n"
        ),
        relative_path="contact.md",
    )


def test_ingestion_and_hybrid_retrieval_through_the_model_server() -> None:
    config = settings()
    host, encoder, cross_encoder = fake_host(config)
    host.load()

    with serving(create_app(config, host=host, load_on_startup=False)) as base_url:
        client = ModelServerClient(base_url, token=TOKEN, timeout_seconds=5)
        embeddings = RemoteEmbeddingService(client, model_name=EMBEDDING_MODEL, dimension=384)
        semantic, lexical = InMemorySemanticIndex(), InMemoryLexicalIndex()
        report = IngestionService(semantic, lexical, embeddings).ingest_documents([_document()])
        retriever = HybridRetriever(
            SemanticRetriever(semantic, embeddings),
            LexicalRetriever(lexical),
            embedding_model=EMBEDDING_MODEL,
            embedding_dimension=384,
            rrf_k=60,
            query_max_length=500,
            reranker=RemoteReranker(client, model_name=RERANKER_MODEL),
            reranker_model=RERANKER_MODEL,
        )
        result = retriever.retrieve("contact isolation gloves", top_k=3)
        unauthorized = ModelServerClient(base_url, token="x" * 32, timeout_seconds=5)
        with pytest.raises(KnowledgeBackendUnavailableError):
            RemoteEmbeddingService(
                unauthorized, model_name=EMBEDDING_MODEL, dimension=384
            ).embed_query("x")
        unauthorized.close()
        client.close()

    assert report.success
    assert result.retrieval_metadata.reranked
    assert result.results[0].document_id == "contact-isolation-sop"
    assert all(p.rerank_score is not None and math.isfinite(p.rerank_score) for p in result.results)
    # Queries were embedded by the server's model, with its query instruction.
    assert any(call[0].startswith("Represent this sentence") for call in encoder.calls)
    assert cross_encoder.pairs
