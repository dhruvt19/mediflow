"""Concurrent retrieval benchmark (AUD-027).

Runs the production retrieval path (``RagRuntime.retrieve``: embeddings,
Qdrant + Elasticsearch, fusion, cross-encoder rerank) from a thread pool, the
way FastAPI runs sync endpoints, and reports latency percentiles and
throughput per concurrency level. Read-only: it only queries the indexes.

Every request uses a distinct query by default, so caches cannot flatter the
result; ``--repeat`` measures the repeated-query case separately.

    python -m app.rag.benchmark --concurrency 1,10,50 --requests 100
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

_GOLDEN = Path(__file__).resolve().parents[2] / "data" / "knowledge" / "golden" / "dataset.json"


@dataclass(frozen=True, slots=True)
class LevelResult:
    concurrency: int
    requests: int
    errors: int
    p50_ms: float
    p95_ms: float
    p99_ms: float
    max_ms: float
    throughput_rps: float


def percentile(values: Sequence[float], fraction: float) -> float:
    """Nearest-rank percentile; ``fraction`` in (0, 1]."""

    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, min(len(ordered), round(fraction * len(ordered) + 0.5)))
    return ordered[rank - 1]


def benchmark_queries(*, count: int, repeat: bool) -> list[str]:
    base = [item["query"] for item in json.loads(_GOLDEN.read_text(encoding="utf-8"))["queries"]]
    if repeat:
        return [base[index % len(base)] for index in range(count)]
    # A distinct suffix per request defeats query-level caches honestly.
    return [f"{base[index % len(base)]} (request {index})" for index in range(count)]


def run_level(
    retrieve: Callable[[str], object], queries: Sequence[str], *, concurrency: int
) -> LevelResult:
    latencies: list[float] = []
    errors = 0

    def one(query: str) -> float | None:
        started = time.perf_counter()
        try:
            retrieve(query)
        except Exception:  # noqa: BLE001 - counted, the benchmark keeps going  # pylint: disable=broad-exception-caught
            return None
        return (time.perf_counter() - started) * 1000

    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        for latency in pool.map(one, queries):
            if latency is None:
                errors += 1
            else:
                latencies.append(latency)
    elapsed = time.perf_counter() - started
    return LevelResult(
        concurrency=concurrency,
        requests=len(queries),
        errors=errors,
        p50_ms=round(statistics.median(latencies), 1) if latencies else 0.0,
        p95_ms=round(percentile(latencies, 0.95), 1),
        p99_ms=round(percentile(latencies, 0.99), 1),
        max_ms=round(max(latencies), 1) if latencies else 0.0,
        throughput_rps=round(len(latencies) / elapsed, 2) if elapsed else 0.0,
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Concurrent retrieval benchmark (AUD-027)")
    parser.add_argument("--concurrency", default="1,10,50")
    parser.add_argument("--requests", type=int, default=100)
    parser.add_argument("--repeat", action="store_true", help="reuse the golden queries")
    parser.add_argument("--warmup", type=int, default=3)
    args = parser.parse_args(argv)

    from app.core.config import get_settings
    from app.rag.runtime import RagRuntime

    settings = get_settings()
    runtime = RagRuntime.create(settings)

    def retrieve(query: str) -> object:
        return runtime.retrieve(
            query, top_k=settings.rag_top_k, candidate_k=settings.rag_candidate_k
        )

    for query in benchmark_queries(count=args.warmup, repeat=True):
        retrieve(query)  # load models and open connections before timing
    levels = [int(item) for item in str(args.concurrency).split(",") if item.strip()]
    results = []
    for level in levels:
        queries = benchmark_queries(count=max(args.requests, level), repeat=args.repeat)
        results.append(asdict(run_level(retrieve, queries, concurrency=level)))
        print(json.dumps(results[-1]), file=sys.stderr, flush=True)
    print(
        json.dumps(
            {
                "embedding_model": settings.embedding_model,
                "reranker_model": settings.reranker_model,
                "rerank_candidates": settings.rag_rerank_candidates,
                "repeat_queries": args.repeat,
                "levels": results,
            },
            indent=2,
        )
    )
    return 0 if all(item["errors"] == 0 for item in results) else 1


if __name__ == "__main__":
    sys.exit(main())
