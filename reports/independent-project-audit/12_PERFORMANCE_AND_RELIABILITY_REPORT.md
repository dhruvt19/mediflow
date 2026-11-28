# 12 — Performance and Reliability Report

All numbers were **measured** on the audit host (Windows 11, 8 vCPU, local Docker; single uvicorn process; pooled keep-alive httpx clients) unless explicitly labelled *estimate*. Local measurements do not predict production capacity. Raw data: `evidence/live/perf-pooled.json`, `evidence/live/probe-*.json`, backend logs.

> Methodology note: an initial run that created a new httpx client per request reported ~500 ms per health call. That was a client-side artefact on this host (connection/SSL context set-up) and has been discarded; all figures below use pooled clients.

## 1. API latency and throughput (measured)

| Endpoint / workload | Concurrency | n | p50 | p95 | Throughput |
|---|---|---|---|---|---|
| `GET /health`, traffic controls **on** | 1 | 30 | 4.0 ms | 4.6 ms | 223 req/s |
| `GET /health`, traffic controls **on** | 20 | 100 | 69.6 ms | 93.1 ms | **242 req/s** |
| `GET /health`, traffic controls **off** | 20 | 100 | 36.8 ms | 47.0 ms | **488 req/s** |
| `GET /patients?limit=50` (admin) | 1 | 30 | 27.2 ms | 34.9 ms | 31 req/s |
| `GET /patients?limit=50` (admin) | 10 | 100 | 82.0 ms | 460.7 ms | 58 req/s |
| `GET /encounters` (doctor, scoped) | 10 | 100 | 151.9 ms | 509.7 ms | 44 req/s |

Finding: the SQLite usage-control store (`synchronous=EXTRA`, `BEGIN IMMEDIATE`, one write per request) **halves** throughput even for the cheapest endpoint (AUD-027). It is also single-host by design.

## 2. RAG retrieval (measured)

| Workload | n | p50 | p95 | max | Throughput |
|---|---|---|---|---|---|
| First query after start (cold model load) | 1 | 23.9 s | — | — | — |
| Sequential hybrid + rerank | 20 | 1.44 s | **1.78 s** | 1.99 s | 0.67 req/s |
| Concurrency 5 | 20 | 5.91 s | **7.07 s** | 7.08 s | 0.83 req/s |
| Concurrency 10 | 20 | 10.9 s | **12.6 s** | 12.8 s | 0.90 req/s |

Throughput is flat (~0.7–0.9 req/s) regardless of concurrency: embedding + cross-encoder inference runs synchronously in the API process and saturates CPU. **NFR-001 (p95 ≤ 2 s) holds for one user only; NFR-002 (≥500 concurrent encounters) is not achievable with this architecture** (*estimate*: would need ~100× more retrieval throughput — a separate batched model-serving tier, GPU or ONNX/quantised models, query-embedding caching and horizontal scaling).

## 3. AI pipeline latency (measured, small n)

| Operation | Observed |
|---|---|
| Workflow start incl. LLM query generation + retrieval + documentation (cold process) | 37.8 s |
| Same, warm process | 6.1–6.9 s |
| Provider call: query generation | 0.5–1.7 s (≈0.6k tokens) |
| Provider call: documentation draft | 2.3–3.5 s (≈4–5.7k tokens, 0.7–1.2k reasoning tokens) |
| Pre-visit summary | 4.2 s |
| Clinical proposals | 1.75 s |
| AI intake interview (6 questions, 11 provider calls) | ≈ 20 s total |

NFR-001 draft target (≤ 8 s p95) is met when warm and the provider is not rate-limiting; it is violated by cold start and by provider throttling (see §4).

## 4. Reliability findings

| Area | Observation | Issue |
|---|---|---|
| Provider rate limits | 6 of 31 provider attempts were rate-limited; client retried 3× within ~2 s, ignored Retry-After; workflow start → 500, regenerate → 503 | AUD-005 |
| Lease accounting | One timeout created a permanent uncertain lease → same user 429 indefinitely, `/ready` 503 (healthcheck unhealthy). Developer store already wedged with 3 such leases since 2026-11-04 | AUD-004 |
| Transactions around LLM calls | Generation runs inside DB transactions/advisory locks (static) | AUD-026 |
| Checkpoint durability | Paused workflow survived Postgres container restart + API restart and resumed | PASS |
| Data persistence | Row counts identical across Postgres restart (volume-backed) | PASS |
| Concurrency correctness | Idempotent replay correct over real connections; void/payment race leaves inconsistent invoice (1/8) | AUD-012 |
| Graceful degradation | RAG backend down → whole workflow fails (`workflow_execution_failed`) rather than drafting without knowledge (observed in orphan-test run without RAG) | AUD-005 / design |
| Unbounded resources | No global request-body limit before auth (static); quota store bounded (`traffic_max_rows`) | AUD-019 |

## 5. Caching, pooling, background work

* SQLAlchemy and LangGraph use connection pools; no Redis or HTTP caching layer; no query-embedding cache; models loaded once per process (lazy).
* No background job system: all AI work runs inline in request handlers (HTTP 201 after up to ~38 s). There is no queue, so slow providers tie up request workers.
* Frontend: N+1 patient-name fetches and duplicate `/users/me` per navigation (AUD-044).

## 6. Recommendations (prioritised)

1. Fix lease expiry and backoff (T-01.2, T-01.3) — biggest reliability gains for minimal effort.
2. Move generation off request threads (job queue + polling/SSE) and out of DB transactions (T-04.2).
3. Separate model-serving for embeddings/reranking with batching; cache query embeddings; horizontally scale API workers; move quotas to Redis/Postgres (T-07.3).
4. Add k6/Locust load tests with SLO assertions in CI against a disposable stack.
