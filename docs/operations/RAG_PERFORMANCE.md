# Knowledge retrieval performance (AUD-027)

Measured on 27 November 2026 on the development laptop: 8 logical CPUs, torch
2.14 CPU, the demo's Qdrant and Elasticsearch in Docker, BGE-small embeddings,
an MS MARCO MiniLM-L6 cross-encoder reranking 20 candidates, and a 43-chunk corpus.
Tool: `python -m app.rag.benchmark --concurrency 1,10,50` (production retrieval path,
read-only, one distinct query per request so caches cannot help). Raw results:
`reports/ci/aud027/`. The machine was under memory pressure, so expect ±20% between runs.

## What was wrong

1. **`localhost` cost about 2 s per new connection.** On Windows `localhost` resolves
   to `::1` first. The containers publish IPv4 only, so every new connection waited
   about 2 s for the IPv6 refusal before falling back. One search paid this about 4
   times: Qdrant 6.2 s, Elasticsearch 2.1 s, about 12 s per retrieval in all. The
   defaults are now `127.0.0.1` (backend settings, frontend `BACKEND_API_URL`, demo
   scripts, `.env.example`). The same retrieval now takes about 1.8 s.
2. **Retrieval is CPU-bound, at about 1.3 CPU-seconds each,** mostly the
   cross-encoder. With unlimited concurrency, throughput *falls* under load,
   because each request starts its own torch thread pool on the same cores.

## Measurements (127.0.0.1 in every row)

| Concurrent | Unlimited (before) | 2 slots per model | **4 slots per model (default)** |
|---|---|---|---|
| 1 | p50 1.8 s, p95 2.4 s, 0.53 req/s | p50 1.7 s, p95 2.5 s | — |
| 10 | p95 14.1 s, 0.75 req/s | p95 17.2 s, 0.63 req/s, 4 × 503 | **p95 16.7 s, 0.76 req/s, no errors** |
| 50 | every request ≈ 91 s, 0.54 req/s | 14 served (p95 24 s), 36 × 503 | **19 served (p95 26 s), 31 × 503, 0.72 req/s** |

**Micro-batching was tried and rejected.** One worker thread per model, coalescing
concurrent requests, reached about 8 reranked pairs/s against about 15 without it.
Batching saves no compute on a CPU-bound transformer, and one worker uses only part of
the cores; 7 of 10 concurrent requests then timed out. It would pay off on a GPU
server, not here.

## What changed

- **Bulkhead** (`app/rag/inference.py`, `RAG_MAX_CONCURRENT_INFERENCES=4`): at most 4
  concurrent calls per model. Throughput holds at about 0.75 req/s instead of
  collapsing. A request that cannot start within `RAG_REQUEST_TIMEOUT_SECONDS` (10 s)
  gets a retryable **503 `knowledge_backend_unavailable`** ("models are busy"), not a
  minute-long wait. Model loading happens before the timeout starts, so a cold start
  is never reported as overload.
- **Query-embedding cache** (`RAG_QUERY_EMBEDDING_CACHE_SIZE=2048`): repeated queries
  skip the embedding model. It does not help the reranker or unique queries.
- **Benchmark tool** (`app/rag/benchmark.py`) for repeatable measurements.

## The target is not met

The NFR is p95 ≤ 2 s at 50 concurrent retrievals. At about 0.75 retrievals per second
per 8-core host, 50 concurrent requests need roughly 25 req/s, about 30× this host. No
in-process change gets there. It needs a separate **model-serving tier**: the
embedding model and cross-encoder behind their own service, on a GPU or on enough CPU
workers, with dynamic batching (which pays off there), scaled independently of the
API. That tier now exists (below). Running it on the same host does not meet the
target: the target needs the tier's hardware, not just its process boundary. Smaller levers, which trade relevance for speed and must be re-checked with
`python -m app.rag.cli evaluate`: fewer rerank candidates (`RAG_RERANK_CANDIDATES`, now
20) and shorter passages for the cross-encoder.

The usage-control store still fsyncs on every admission (SQLite, `synchronous=EXTRA`).
That is a deliberate integrity choice for the spending quotas and is not loosened
here. It also limits the API to one replica. Moving it to PostgreSQL or Redis belongs
to the scale-out work (see `PRODUCTION_DEPLOYMENT.md`).

## The model-serving tier (AUD-027)

`python -m app.model_server` (`backend/app/model_server/`) runs the embedding model and
the cross-encoder in their own process. The API uses it when `MODEL_SERVER_URL` is set
(`app/rag/remote_models.py`, wired in `app/rag/runtime.py`); without it the models run
in-process exactly as before. Ingestion (`python -m app.rag.cli ingest`) goes through
the same path, so both sides always embed with the same model.

| Aspect | Behaviour |
|---|---|
| Endpoints | `POST /v1/embed` `{texts, kind: "query"\|"document"}` → `{model, dimension, vectors}`; `POST /v1/rerank` `{query, passages}` → `{model, scores}` in passage order; `GET /healthz` (alive; 503 if loading failed); `GET /readyz` (200 once both models are loaded and warmed up, else 503 + `Retry-After`). |
| Authentication | `Authorization: Bearer $MODEL_SERVER_TOKEN`, compared with `hmac.compare_digest` in an ASGI middleware, before the body is read. Outside `APP_ENV=development`/`test`, an unset `APP_ENV` included, the server refuses to start without a token of at least 32 characters. Without a token it binds to loopback only. |
| Request bounds | `MODEL_SERVER_MAX_TEXTS` (64), `MODEL_SERVER_MAX_TEXT_CHARS` (8192, the rerank query included) and `MODEL_SERVER_MAX_REQUEST_CHARS` (262 144) give **413**. The body is capped in bytes before parsing (the API's `RequestBodyLimitMiddleware`). A malformed body gives **422**, with field locations only and the input never echoed. |
| Overload | One `InferenceLimiter` per model (`RAG_MAX_CONCURRENT_INFERENCES`, queue timeout `RAG_REQUEST_TIMEOUT_SECONDS`). A request that gets no slot in time gets **503 `models_busy`** with `Retry-After` (`MODEL_SERVER_RETRY_AFTER_SECONDS`, 2). The API forwards it as its usual retryable 503 `knowledge_backend_unavailable`, with the same `Retry-After`. While the models load, the response is 503 `models_loading`. |
| Logging | One line per request: operation, outcome, `text_count`, `character_count`, `duration_ms`. Query and passage text is never logged: the shared `StructuredFormatter` serialises no messages, and the model server adds only those two integer fields. |
| API client | One pooled `httpx.Client` (32 connections, `MODEL_SERVER_TIMEOUT_SECONDS`, environment proxies ignored). It checks the model name, dimension, vector and score counts, and that every number is finite. Transport errors, timeouts, 5xx, 401/403 and malformed replies become a 503 `knowledge_backend_unavailable`. Vectors from a different embedding model are refused. |
| Configuration | Its own settings (`app/model_server/settings.py`), so the service holds no database, JWT, search or LLM credential. It shares variable names with the API (`EMBEDDING_MODEL`, `*_REVISION`, `RAG_MAX_CONCURRENT_INFERENCES`, ...). The query-embedding cache (`RAG_QUERY_EMBEDDING_CACHE_SIZE`) lives in the server, where every API replica shares it. |

Set `MODEL_SERVER_TIMEOUT_SECONDS` on the API above the server's
`RAG_REQUEST_TIMEOUT_SECONDS` plus one inference. An overloaded tier then answers
503 + `Retry-After` before the client gives up. The compose file uses 15 s against 10 s.

### Measured on this laptop (28 November 2026)

This run measured the model work of one retrieval: embed one query, then cross-encode
20 corpus passages. That is the CPU-bound part of `RagRuntime.retrieve`. It ran
in-process and through the model server on loopback (`127.0.0.1`), each with 4 slots
per model. Both used the real cached models at the pinned revisions with
`HF_HUB_OFFLINE=1`, and every request had a distinct query. Qdrant, Elasticsearch and
PostgreSQL were not involved, so these numbers sit below the end-to-end figures above.
The machine was the same 8-logical-CPU laptop; expect ±20% between runs. Raw
results: `reports/ci/aud027/model-tier-20261128-*.json`.

| Concurrent | In-process | Model server (torch default threads) | Model server, `OMP_NUM_THREADS=1` |
|---|---|---|---|
| 1 (40 req) | p50 1.51 s, p95 2.16 s, 0.65 req/s | p50 1.34 s, p95 1.75 s, 0.75 req/s | p50 2.70 s, p95 3.33 s, 0.39 req/s |
| 10 (40 req) | p95 13.3 s, 0.85 req/s, no errors | p95 13.0 s, 0.87 req/s, no errors | 24 of 40 refused (503), 0.29 req/s |
| 50 (50 req) | 20 served (p95 23.4 s), 30 × 503, 0.85 req/s | 19 served (p95 24.2 s), 31 refused, 0.77 req/s | 12 served, 38 refused, 0.47 req/s |

What this shows, and what it does not:

* **On one machine the tier changes neither throughput nor latency.** In-process and
  remote are within run-to-run noise of each other: about 0.85 req/s at 10
  concurrent, and the same overload behaviour at 50. Of the 31 remote refusals at 50
  concurrent, the tier logged 30 as `busy` 503s. At concurrency 1 the server's own
  `duration_ms` medians were 1.29 s for the 20-passage rerank and 44 ms for the query
  embedding, against a 1.34 s end-to-end p50, so the loopback HTTP hop and JSON are
  lost in the noise. What the tier adds here is isolation and a unit that can be
  scaled separately, not CPU.
* **Threads per inference matter.** With `OMP_NUM_THREADS=1`, the 4 slots used 4 of
  the 8 logical CPUs and throughput roughly halved. Throughput follows the cores
  actually used. The compose default (`MEDIFLOW_MODELS_THREADS_PER_INFERENCE=1`,
  `MEDIFLOW_MODELS_MAX_CONCURRENT=4`, `MEDIFLOW_MODELS_CPUS=4.0`) keeps
  slots × threads equal to the container's CPU limit. Inside a container, torch
  otherwise sizes its pool from the host's cores, not from the limit, and the
  container gets throttled. Raise threads and CPUs together, for example 4 slots × 2
  threads on 8 CPUs. Containers were not measured here.
* **Privacy check on the same run:** 266 request log lines, none with query or passage
  text. Loading both models with `revision=` and `local_files_only=True` left the
  Hugging Face cache unchanged (paths, sizes and modification times of every file),
  which supports the read-only `model-cache` mount. That was checked on Windows
  only, not in a container.

### Scaling the model tier

* **One host does not gain CPU.** The tier isolates the models from the API process: a
  model crash or memory spike no longer takes the API down, and the models have their
  own CPU and memory limits. It also lets the models scale on their own. On the same
  cores it is the same arithmetic, plus a small HTTP overhead (measured above).
* **Vertical (one container):** raise `MEDIFLOW_MODELS_CPUS` and
  `MEDIFLOW_MODELS_MAX_CONCURRENT` together, and keep
  `MAX_CONCURRENT × MEDIFLOW_MODELS_THREADS_PER_INFERENCE ≤ CPUS`. torch sizes its
  thread pool from the host's cores, not from the container's CPU limit (the compose
  file sets `OMP_NUM_THREADS` for that reason). Throughput is capped by
  cores ÷ CPU-seconds per retrieval, about 1.3 CPU-s on this laptop.
* **Horizontal:** run replicas on **other hosts** and put an L7 load balancer in front
  (for example an nginx `upstream` with keep-alive, or an internal ALB / ECS service).
  Point `MODEL_SERVER_URL` at the balancer and give every replica the same token, model
  revisions and seeded cache. `docker compose up --scale models=N` on one host adds no
  CPU. Docker's round-robin DNS together with the client's keep-alive pool also spreads
  load unevenly, so it is not a load balancer.
* **Capacity for the NFR** (p95 ≤ 2 s at 50 concurrent, about 25 retrievals/s): at
  about 1.3 CPU-s each, that is about 33 busy cores of model tier, before headroom.
  That means several CPU hosts behind a balancer, or one GPU host. A GPU tier needs a
  CUDA image (the backend image pins `torch==2.15.0+cpu`). Dynamic batching, measured
  slower on CPU, pays off there; it is not implemented.
* **API replicas** are still limited to one by the usage-control store (see above).
  Scaling the model tier does not change that.

## Model identity and read-only query paths (AUD-051, AI-21)

* **Pinned revisions.** `EMBEDDING_MODEL_REVISION` and `RERANKER_MODEL_REVISION` pass
  `revision=` to `SentenceTransformer` / `CrossEncoder`. `RAG_MODELS_LOCAL_FILES_ONLY=true`
  forbids any download. The locked values are in `backend/phase12_e2e/model-lock.json`:
  `BAAI/bge-small-en-v1.5` @ `5c38ec7c405ec4b44b94cc5a9bb96e735b38267a` and
  `cross-encoder/ms-marco-MiniLM-L-6-v2` @ `233902d25c440f23af6f7d6e94d2946bac0bee0a`.
  Set them on whichever process loads the models: the model server (the compose file
  does this by default), or the API when `MODEL_SERVER_URL` is unset. Unset means
  "whatever the cache's `main` ref points at", as before.
* **Each generation records its model.** `knowledge_index_generations.embedding_model`
  and `embedding_dimension` are written when a build starts. Retrieval refuses a live
  generation written by a different embedding model, even one of the same dimension,
  with **503 `knowledge_embedding_model_mismatch`** (a subtype of
  `knowledge_not_initialized`, so existing callers degrade the same way). Every strategy
  is refused, lexical included, because the deployment is misconfigured until
  re-ingestion. A legacy generation (columns NULL, built before this change) is still
  served, with one warning per process (`rag.generation.model_unrecorded`). The next
  `python -m app.rag.cli ingest` records the model. The check reads the identity
  through the same 15 s active-generation cache, so it adds no database round trip.
* **Query paths never create indexes.** Qdrant `search`/`count` and Elasticsearch
  `search`/`count` used to call `ensure_ready()`, which created an empty collection or
  index when it was missing. They now verify read-only and raise
  `KnowledgeNotInitializedError` (503 `knowledge_not_initialized`). Qdrant checks the
  collection and its vector size once, then relies on the query's own 404, which
  re-arms the check. Elasticsearch relies on the search's `index_not_found` and makes no
  extra round trip. Creation happens only in `python -m app.rag.cli init` and ingestion.

## Chunk metadata and reranker input (AUD-051, AI-20)

* **Section labels.** A small chunk merged into the previous one used to keep only the
  first chunk's section. It now lists every section it spans, in order and without
  repeats, for example `Purpose; Recognition; Immediate response for an alert patient
  who can swallow`. Before, 35 of the 43 corpus chunks carried only their first section's label. Chunk ids,
  text and content hashes are unchanged: all 43 were compared before and after, and
  the golden dataset still resolves.
* **Cross-encoder input.** The cap on characters passed to the cross-encoder was 1800,
  below the chunker's maximum of 3200 (`app.rag.chunking.MAX_CHARS`). It now equals
  that maximum (`DEFAULT_PASSAGE_CHARS = MAX_CHARS`), so the only truncation left is
  the model's own 512-token input limit, applied by its tokenizer to the query/passage
  pair. The remote reranker applies the same cap. The largest chunk of the current
  corpus is 1499 characters, so today's corpus is scored exactly as before.
  `RAG_MIN_RERANK_SCORE` needs re-calibration only once the corpus has chunks over
  1800 characters.
* **Section matching.** In Elasticsearch, `section` is a `keyword` field, so inside
  `multi_match` it only matched an exact, whole heading. The mapping now adds an
  analysed `section.text` sub-field (English analyser), and BM25 matches
  `text^2, title, section.text`. The keyword field stays for exact filters. Ingestion
  adds the sub-field to an existing index with `put_mapping`. Elasticsearch indexes it
  only for documents written afterwards, which the next generation rebuild
  (`cli ingest`) covers for every live document. Until then, older documents simply
  do not match on headings.
