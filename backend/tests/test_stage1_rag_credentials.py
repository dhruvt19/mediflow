"""RAG credentials reach only the vendor client, without exposing URLs in startup logs."""

from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.rag import runtime


def test_qdrant_key_is_private_and_passed_to_client(monkeypatch, caplog) -> None:
    secret = "synthetic-vector-credential"
    settings = Settings(_env_file=None, app_env="test", qdrant_api_key=secret)
    assert secret not in repr(settings)
    for name in (
        "QdrantClient",
        "Elasticsearch",
        "QdrantRepository",
        "ElasticsearchRepository",
        "SentenceTransformerEmbeddingService",
        "CrossEncoderReranker",
        "HybridRetriever",
        "SemanticRetriever",
        "LexicalRetriever",
        "IngestionService",
    ):
        monkeypatch.setattr(runtime, name, Mock())
    instance = runtime.RagRuntime.create(settings)
    assert runtime.QdrantClient.call_args.kwargs["api_key"] == secret
    instance.close()
    assert secret not in caplog.text


def test_separate_ingestion_clients_are_used_and_closed(monkeypatch) -> None:
    settings = Settings(
        _env_file=None,
        app_env="test",
        rag_separate_ingestion_credentials=True,
        qdrant_api_key="query-synthetic",
        qdrant_ingestion_api_key="ingest-synthetic",
        elasticsearch_username="query",
        elasticsearch_password="query-synthetic",
        elasticsearch_ingestion_username="ingestion",
        elasticsearch_ingestion_password="ingest-synthetic",
    )
    query_q, ingest_q, query_es, ingest_es = Mock(), Mock(), Mock(), Mock()
    monkeypatch.setattr(runtime, "QdrantClient", Mock(side_effect=[query_q, ingest_q]))
    monkeypatch.setattr(runtime, "Elasticsearch", Mock(side_effect=[query_es, ingest_es]))
    for name in (
        "QdrantRepository",
        "ElasticsearchRepository",
        "SentenceTransformerEmbeddingService",
        "CrossEncoderReranker",
        "HybridRetriever",
        "SemanticRetriever",
        "LexicalRetriever",
        "IngestionService",
    ):
        monkeypatch.setattr(runtime, name, Mock())
    instance = runtime.RagRuntime.create(settings)
    assert runtime.QdrantRepository.call_args_list[0].args[0] is query_q
    assert runtime.QdrantRepository.call_args_list[1].args[0] is ingest_q
    assert runtime.ElasticsearchRepository.call_args_list[0].args[0] is query_es
    assert runtime.ElasticsearchRepository.call_args_list[1].args[0] is ingest_es
    instance.close()
    for client in (query_q, ingest_q, query_es, ingest_es):
        client.close.assert_called_once()


def test_strict_identity_mode_refuses_missing_or_shared_secrets() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, app_env="test", rag_separate_ingestion_credentials=True)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, app_env="test", elasticsearch_ingestion_username="ingestion")


@pytest.mark.parametrize(
    "status,expected", [(401, "unauthorized"), (403, "unauthorized"), (500, "unreachable")]
)
def test_vendor_health_does_not_misclassify_authentication(status, expected) -> None:
    from app.rag.infrastructure.elasticsearch_repository import ElasticsearchRepository
    from app.rag.infrastructure.qdrant_repository import QdrantRepository

    error = RuntimeError("Private vendor response must not be returned")
    error.status_code = status
    query_client = Mock()
    query_client.get_collections.side_effect = error
    vector = QdrantRepository(query_client, collection_name="synthetic", vector_size=384)
    assert vector.health().detail == expected
    lexical_client = Mock()
    lexical_client.ping.return_value = False
    lexical_client.info.side_effect = error
    lexical = ElasticsearchRepository(lexical_client, index_name="synthetic")
    assert lexical.health().detail == expected
