# Knowledge generation lifecycle (S03.02)

Status: implemented in Stage 3. Fixes audit finding A02.

## Problem

Before Stage 3, `IngestionService.ingest_chunks` deleted a document version from Qdrant and Elasticsearch, then embedded, then upserted. Chunk IDs are deterministic per `(document_id, version, chunk_index)`, so a re-ingestion wrote over the live points in place. Any failure after the delete removed or mixed the corpus that readers were using:

- an embedding failure emptied both indexes;
- a write failure on one backend left one index empty and the other serving the new text.

`tests/test_stage3_preservation.py` reproduces all three cases. Its failing run on the unfixed code is retained as `reports/stage-3-data-integrity/evidence/s03-01-red-before-fix.xml`.

## Model

A **generation** is one complete, immutable snapshot of the knowledge corpus, stored in both indexes under its own generation ID.

- Every point and document carries `generation_id` and `content_sha256` fields.
- Physical IDs are derived from the generation and the logical chunk ID: `uuid5(NS, "<generation_id>:<chunk_id>")` in Qdrant, `"<generation_id>:<chunk_id>"` in Elasticsearch. Two generations never share a physical record, so staging one can never touch another.
- The logical `chunk_id` is unchanged, so citations, the golden dataset and grounding checks are unaffected.

### The authoritative publication record

PostgreSQL table `knowledge_generations` is the only authority on what readers may see. The **active generation** is the single row with `state = 'active'`. A partial unique index (`uq_knowledge_generations_single_active`) makes a second active row impossible.

Elasticsearch and Qdrant are never asked to agree atomically with each other or with PostgreSQL. A SQL commit flips which generation is active. The data for that generation was already complete and verified in both indexes before the flip.

### States

```
staging ──► validated ──► active ──► retired ──► purged
   │            │                       ▲  │
   └──► abandoned ◄─────────────────────┘  └──► active   (rollback)
            │
            └──► purged
```

| State | Meaning | Visible to readers |
|---|---|---|
| `staging` | Row created; data being written to both indexes | No |
| `validated` | Counts and per-chunk fingerprints read back from both indexes match the manifest | No |
| `active` | The one published generation | Yes |
| `retired` | Superseded; data kept for in-flight readers and rollback | No |
| `abandoned` | Failed, lost a publish race, or found stale after a crash | No |
| `purged` | Index data deleted; row kept as history | No |

Rows are never deleted, so the history of every publication, failure and rollback stays inspectable.

## Ingestion protocol (S03.03)

`IngestionService.ingest_documents(documents)` and `ingest_corpus()` publish a complete snapshot of exactly the given documents.

1. **Prepare (no writes):** chunk every document, reject a snapshot that contains two versions of one `document_id`, compute each chunk's `content_sha256` and the snapshot's `manifest_sha256`.
2. **Replay check:** if the active generation has the same `manifest_sha256` and embedding model, return an `unchanged` report and write nothing.
3. **Embed** every chunk. A failure here stops the run before any index write.
4. **Stage:** record the generation (`staging`, with `base_generation_id` = the active generation seen at step 2), then write all points and documents tagged with the new generation ID.
5. **Validate:** read back `(chunk_id, content_sha256)` for the generation from both indexes, with pagination, and compare them with the manifest. Any missing, extra or changed record fails validation. On success the row becomes `validated`.
6. **Publish:** in one SQL transaction, take a PostgreSQL advisory lock, compare-and-swap the active generation (it must still be `base_generation_id`), mark the old one `retired`, and mark the new one `active`.
7. **Clean up:** purge eligible old generations (see retention).

Any failure in steps 3–6 marks the new generation `abandoned`, makes a best-effort purge of its data, and leaves the active generation untouched. A process crash leaves a `staging` or `validated` row and invisible data. Garbage collection marks such rows `abandoned` once they are older than `stale_after` (default 1 hour), then purges them.

### Concurrent publishers

Two ingestions may stage concurrently, because their physical records never collide. Only one can publish from a given base. The loser's compare-and-swap fails, so its generation is marked `abandoned` with `failure_reason = 'publish_conflict'`, and the caller receives `KnowledgePublicationConflictError`. The advisory lock serializes the publish transaction itself. The partial unique index is the final guard.

## Retrieval (S03.02)

`HybridRetriever.retrieve` reads the active generation once at the start of each request and passes that ID to both the semantic and lexical searches. Both backends therefore answer from the same snapshot, even if a publish happens mid-request. The ID is reported as `RetrievalMetadata.knowledge_generation_id`. With no active generation, retrieval raises `KnowledgeNotInitializedError`, the existing "not initialized" contract.

## Retention, rollback and garbage collection (S03.04)

- **Reader grace:** a generation retired at time T keeps its data until at least `T + retired_grace` (default 15 minutes). That is far longer than any retrieval request, so a reader that captured it just before retirement finishes normally.
- **Rollback window:** the most recent `keep_retired` (default 1) retired generations are kept regardless of age. `rag rollback <generation_id>` re-activates a retired, unpurged generation with the same compare-and-swap.
- **Purge** deletes a generation's records from both indexes by `generation_id` filter. It is idempotent, and the row becomes `purged` only after both deletes succeed.
- **Pre-Stage-3 data:** points and documents without `generation_id` are never visible to retrieval. `rag gc --purge-unversioned` deletes them explicitly once an active generation exists.

## Failure coverage

| Failure | Outcome |
|---|---|
| Embedding failure | Nothing written; active unchanged |
| One backend's write fails | New generation `abandoned` and purged; active unchanged |
| Write times out | Same as a failed write |
| Validation mismatch (partial write, wrong content) | `abandoned`; active unchanged |
| Crash before publish | Stale `staging`/`validated` row → `abandoned` by GC |
| Crash after publish commit, before cleanup | New generation already active; GC finishes the purge |
| Replay of the same snapshot | `unchanged`; no writes |
| Concurrent publish from the same base | One wins; the other is `abandoned` (`publish_conflict`) |
| Document removed or version superseded | Absent from the next snapshot, so absent from the new active generation; the old data is purged only after the grace period |

## Operations

```
python -m app.rag.cli ingest                       # publish the corpus as a new generation
python -m app.rag.cli generations                  # list generations and states
python -m app.rag.cli rollback <generation_id>     # re-activate a retired generation
python -m app.rag.cli gc [--purge-unversioned]     # abandon stale, purge expired
```

Upgrading an existing deployment: run `alembic upgrade head`, then `python -m app.rag.cli ingest`. Until the first generation is published, retrieval reports "not initialized" rather than serving untracked data.
