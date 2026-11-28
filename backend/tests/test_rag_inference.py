"""AUD-027: bounded model concurrency (bulkhead) and the query-embedding cache.

Fake models only: these tests check admission, overload handling and caching,
not model quality.
"""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.core.exceptions import KnowledgeBackendUnavailableError, KnowledgeEmbeddingError
from app.rag.embeddings import SentenceTransformerEmbeddingService
from app.rag.inference import InferenceLimiter, LruCache
from app.rag.reranker import CrossEncoderReranker


def test_the_limiter_never_runs_more_than_its_slots() -> None:
    limiter = InferenceLimiter(2, queue_timeout=5)
    running = 0
    peak = 0
    lock = threading.Lock()

    def work(_: int) -> None:
        nonlocal running, peak
        with limiter.slot():
            with lock:
                running += 1
                peak = max(peak, running)
            time.sleep(0.02)
            with lock:
                running -= 1

    with ThreadPoolExecutor(max_workers=12) as pool:
        list(pool.map(work, range(24)))

    assert peak == 2
    assert limiter.rejected == 0


def test_a_caller_that_cannot_get_a_slot_in_time_is_refused() -> None:
    limiter = InferenceLimiter(1, queue_timeout=0.05)
    release = threading.Event()
    entered = threading.Event()

    def hold() -> None:
        with limiter.slot():
            entered.set()
            release.wait(timeout=5)

    holder = threading.Thread(target=hold)
    holder.start()
    assert entered.wait(timeout=5)
    with pytest.raises(TimeoutError), limiter.slot():
        pass
    release.set()
    holder.join(timeout=5)

    assert limiter.rejected == 1
    with limiter.slot():  # the slot is free again
        pass


def test_zero_slots_means_unlimited() -> None:
    limiter = InferenceLimiter(0, queue_timeout=0.01)
    with limiter.slot(), limiter.slot(), limiter.slot():
        pass
    with pytest.raises(ValueError):
        InferenceLimiter(-1)


def test_the_lru_cache_is_bounded_and_counts_hits() -> None:
    cache: LruCache[str, int] = LruCache(2)
    cache.put("a", 1)
    cache.put("b", 2)
    assert cache.get("a") == 1  # "a" is now most recent
    cache.put("c", 3)  # evicts "b"

    assert cache.get("b") is None
    assert (cache.get("a"), cache.get("c")) == (1, 3)
    assert len(cache) == 2
    assert (cache.hits, cache.misses) == (3, 1)
    disabled: LruCache[str, int] = LruCache(0)
    disabled.put("a", 1)
    assert disabled.get("a") is None


class _FakeEncoder:
    def __init__(self, release: threading.Event | None = None) -> None:
        self.calls: list[list[str]] = []
        self._release = release

    def encode(self, texts, **kwargs):  # type: ignore[no-untyped-def]
        if self._release is not None:
            self._release.wait(timeout=5)
        self.calls.append(list(texts))
        return [[float(len(text)), 1.0] for text in texts]


def _embeddings(
    encoder: _FakeEncoder | None = None, **kwargs: object
) -> tuple[SentenceTransformerEmbeddingService, _FakeEncoder]:
    service = SentenceTransformerEmbeddingService(
        "fake-model", dimension=2, query_instruction="", **kwargs
    )
    model = encoder or _FakeEncoder()
    service._model = model  # noqa: SLF001 - inject the fake instead of loading a model
    return service, model


def test_query_embeddings_are_cached() -> None:
    service, model = _embeddings(query_cache_size=8)

    first = service.embed_query("fever")
    again = service.embed_query("fever")

    assert first == again == [5.0, 1.0]
    assert model.calls == [["fever"]]  # the second call came from the cache


def test_without_a_cache_every_query_is_encoded() -> None:
    service, model = _embeddings()

    service.embed_query("cough")
    service.embed_query("cough")

    assert model.calls == [["cough"], ["cough"]]


def test_an_embedding_failure_is_a_typed_error() -> None:
    service, model = _embeddings()
    model.encode = lambda texts, **kwargs: (_ for _ in ()).throw(ValueError("boom"))  # type: ignore[method-assign]

    with pytest.raises(KnowledgeEmbeddingError):
        service.embed_query("fever")


def test_overload_is_a_retryable_503_for_both_models() -> None:
    release = threading.Event()
    service, _ = _embeddings(_FakeEncoder(release), max_concurrent=1, timeout_seconds=0.05)

    class _SlowCrossEncoder:
        def predict(self, pairs, **kwargs):  # type: ignore[no-untyped-def]
            release.wait(timeout=5)
            return [1.0 for _ in pairs]

    reranker = CrossEncoderReranker("fake", max_concurrent=1, timeout_seconds=0.05)
    reranker._model = _SlowCrossEncoder()  # noqa: SLF001

    with ThreadPoolExecutor(max_workers=2) as pool:
        busy_embedding = pool.submit(service.embed_query, "first")
        busy_rerank = pool.submit(reranker.rerank, "q", ["a"], top_n=1)
        time.sleep(0.02)  # both slots are now held
        with pytest.raises(KnowledgeBackendUnavailableError) as embedding:
            service.embed_query("second")
        with pytest.raises(KnowledgeBackendUnavailableError):
            reranker.rerank("q", ["b"], top_n=1)
        release.set()
        busy_embedding.result(timeout=5)
        busy_rerank.result(timeout=5)

    assert embedding.value.status_code == 503


def test_a_slow_cold_start_is_not_reported_as_overload() -> None:
    """Model loading happens before the slot timeout starts (first request after boot)."""

    service = SentenceTransformerEmbeddingService(
        "fake", dimension=2, query_instruction="", max_concurrent=1, timeout_seconds=0.05
    )
    loads: list[str] = []

    def slow_load():  # type: ignore[no-untyped-def]
        if service._model is None:  # noqa: SLF001
            time.sleep(0.2)  # longer than the 50 ms slot timeout
            loads.append("loaded")
            service._model = _FakeEncoder()  # noqa: SLF001
        return service._model  # noqa: SLF001

    service._load = slow_load  # type: ignore[method-assign]

    assert service.embed_query("fever") == [5.0, 1.0]
    assert loads == ["loaded"]


class _FakeCrossEncoder:
    def predict(self, pairs, **kwargs):  # type: ignore[no-untyped-def]
        return [float(len(passage)) for _query, passage in pairs]


def test_reranking_orders_by_score_within_the_first_top_n() -> None:
    reranker = CrossEncoderReranker("fake", max_concurrent=2)
    reranker._model = _FakeCrossEncoder()  # noqa: SLF001
    texts = ["aa", "aaaa", "a", "aaa"]

    # Only the first top_n texts are scored (production passes top_n=len(texts)).
    assert reranker.rerank("q", texts, top_n=3) == [(1, 4.0), (0, 2.0), (2, 1.0)]
    assert reranker.rerank("q", texts, top_n=4) == [(1, 4.0), (3, 3.0), (0, 2.0), (2, 1.0)]
