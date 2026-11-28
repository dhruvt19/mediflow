"""CPU inference controls for the retrieval models (AUD-027).

Measured on the 8-core development machine (``python -m app.rag.benchmark``):
each retrieval costs about 1.3 CPU-seconds, mostly the cross-encoder. With
every request thread calling the models at once, throughput *fell* from
0.75 to 0.54 requests/s between 10 and 50 concurrent requests, because each
call starts its own pool of intra-op threads on the same cores. Micro-batching
was tried and measured slower (it saves no compute on a CPU-bound model and
one worker uses only part of the cores), so it is not used.

``InferenceLimiter`` is a bulkhead: at most ``max_concurrent`` model calls run
at once, sized so their threads fill the cores without oversubscribing them.
A caller that cannot start within ``queue_timeout`` seconds gets ``TimeoutError``,
which the model services report as a retryable 503 instead of queueing for a
minute. ``LruCache`` holds deterministic results (a query's embedding).

These keep one process healthy under load. They do not create capacity:
the audit's target (p95 <= 2 s at 50 concurrent) needs model-serving hardware
(GPU or horizontally scaled workers). The tier itself is ``app.model_server``,
which applies the same bulkhead per model; see docs/operations/RAG_PERFORMANCE.md.
"""

from __future__ import annotations

import threading
from collections import OrderedDict
from collections.abc import Hashable, Iterator
from contextlib import contextmanager
from typing import Generic, TypeVar

K = TypeVar("K", bound=Hashable)
V = TypeVar("V")


class InferenceLimiter:
    """Bounded concurrency for one model; ``max_concurrent=0`` means unlimited."""

    def __init__(self, max_concurrent: int, *, queue_timeout: float | None = None) -> None:
        if max_concurrent < 0:
            raise ValueError("max_concurrent must be >= 0")
        self._slots = threading.BoundedSemaphore(max_concurrent) if max_concurrent else None
        self._timeout = queue_timeout
        self.max_concurrent = max_concurrent
        #: Callers refused because no slot freed up in time.
        self.rejected = 0
        self._lock = threading.Lock()

    @contextmanager
    def slot(self) -> Iterator[None]:
        if self._slots is None:
            yield
            return
        acquired = (
            self._slots.acquire(timeout=self._timeout)
            if self._timeout is not None
            else self._slots.acquire()
        )
        if not acquired:
            with self._lock:
                self.rejected += 1
            raise TimeoutError("no inference slot became free in time")
        try:
            yield
        finally:
            self._slots.release()


class LruCache(Generic[K, V]):
    """Thread-safe bounded least-recently-used cache; ``max_entries=0`` disables it."""

    def __init__(self, max_entries: int) -> None:
        self._max = max(max_entries, 0)
        self._data: OrderedDict[K, V] = OrderedDict()
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0

    def get(self, key: K) -> V | None:
        with self._lock:
            if key in self._data:
                self._data.move_to_end(key)
                self.hits += 1
                return self._data[key]
            self.misses += 1
            return None

    def put(self, key: K, value: V) -> None:
        if self._max == 0:
            return
        with self._lock:
            self._data[key] = value
            self._data.move_to_end(key)
            while len(self._data) > self._max:
                self._data.popitem(last=False)

    def __len__(self) -> int:
        with self._lock:
            return len(self._data)
