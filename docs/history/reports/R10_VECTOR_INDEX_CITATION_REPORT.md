# R10 — Vector Index Citation Report

**Date:** 2026-11-17 · **Status:** PASS · **Indexes rebuilt:** no

## 1. Outcome

The existing 43-item knowledge indexes (`mediflow_demo_knowledge` and `mediflow_knowledge`) were queried read-only with a known synthetic golden question. Hybrid, semantic and lexical retrieval all returned the expected chunk at rank 1. Every returned citation ID exists in both Qdrant and Elasticsearch with identical text. Indexes were not rebuilt or overwritten.

## 2. Index inventory (before query)

| Backend | Name | Count | SHA-256 of sorted `(chunk_id, text_sha256)` |
|---|---|---:|---|
| Qdrant | `mediflow_demo_knowledge` | 43 | `325142146669a803571ae44c99684d593ddeab41570d6208d8ac82c2bf00a89d` |
| Elasticsearch | `mediflow_demo_knowledge` | 43 | identical |
| Qdrant | `mediflow_knowledge` | 43 | identical |
| Elasticsearch | `mediflow_knowledge` | 43 | identical |

Both named indexes hold the same 20 synthetic documents / 43 chunks. Payload keys: `chunk_id`, `document_id`, `section`, `version`, `title`, `text`, `category`, `department`, `document_type`, `effective_date`, `source`, `source_reference`, `tags`, `chunk_index`. A leftover empty test collection (`mediflow_test_8f8db68e…`) was not used.

The active Stage 2 API and CLI target `mediflow_demo_knowledge` (matches `backend/.env`).

## 3. Query executed

- Tool: `python -m app.rag.cli retrieve` (read-only). No `init`, `ingest` or `reset`.
- Question (golden `q01_cdiff_soap`): `soap and water after C. difficile contact isolation`
- Expected chunk: `239d5668-8f00-51d7-8971-4949ac4d03f8`
- Dataset: `backend/data/knowledge/golden/dataset.json` v1.0.0

| Strategy | Top-1 chunk | Matches golden |
|---|---|---|
| hybrid + rerank (`--top-k 5`) | `239d5668-…03f8` | yes |
| semantic, no rerank | `239d5668-…03f8` | yes |
| lexical, no rerank | `239d5668-…03f8` | yes |

Hybrid top-5 (artifact `audit/2026-11-17/stage2/r10-retrieve.json`):

| Rank | chunk_id | document_id | Present in Qdrant | Present in ES | Text match |
|---:|---|---|---|---|---|
| 1 | `239d5668-8f00-51d7-8971-4949ac4d03f8` | contact-isolation-sop | yes | yes | yes |
| 2 | `afeb0181-3aef-5b90-a569-436791b71713` | contact-isolation-sop | yes | yes | yes |
| 3 | `317a50aa-f570-584b-a15b-ac2b4fe135f7` | airborne-isolation-sop | yes | yes | yes |
| 4 | `6d3d652d-cabe-5329-bef2-0ee1c804078f` | airborne-isolation-sop | yes | yes | yes |
| 5 | `9f96846b-2506-5997-8d7e-09926600f647` | visitor-restriction-… | yes | yes | yes |

Rank-1 text includes the synthetic SOP rule: wash hands with soap and water after C. difficile contact; alcohol gel alone is not sufficient. `evidence_found` was `true`.

## 4. Citation integrity

Each returned `chunk_id` was fetched by ID from Qdrant (`/points`) and Elasticsearch (`/_doc/{id}`). All five exist in both backends, titles agree, and `payload.text` equals `_source.text`. No citation pointed at a missing or empty chunk.

## 5. After-query fingerprint

Identical to the before fingerprint: 43 / 43, SHA-256 `32514214…a89d`, `same_chunks_and_text: true`. No rebuild, upsert or delete was observed.

## 6. Limits

- Retrieval was exercised through the CLI against the live indexes, not through the authenticated HTTP `/api/v1/knowledge/retrieve` route (that needs a synthetic user, which R6 provisions).
- Index quality beyond this golden hit (full 15-query evaluate) was not re-run; R10 only required a known synthetic question with citation verification.
- Elasticsearch cluster health remains yellow (single-node). That is pre-existing and unrelated to content integrity.
