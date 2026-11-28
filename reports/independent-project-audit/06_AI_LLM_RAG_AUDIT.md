# 06 — AI, LLM and RAG Audit

The highest-priority phase. Static deep-dive (module inventory, call-site table, AI-01…AI-24): [`working-notes/ai_rag_static_review.md`](working-notes/ai_rag_static_review.md). This report records **what actually happened when the AI ran**.

Clinical validity of any output is **not assessed** here; only technical correctness, grounding and safety mechanics.

## 1. LLM integration

| Aspect | Finding | Evidence |
|---|---|---|
| Provider | OpenAI-compatible HTTP client (`app/llm/client.py`); configured for Groq `openai/gpt-oss-120b`; temperature 0; `max_tokens` 4096 | live calls |
| Real vs mock at runtime | **Real** for knowledge-query generation, documentation draft/regeneration, pre-visit summary, clinical proposals, intake question wording and answer extraction. `FakeLlmClient` only in tests/acceptance. With no key, workflow start fails closed (but as HTTP 500) | 31 live attempts; probe A3 |
| Structured output | JSON-schema `response_format` + Pydantic validation, ≤3 attempts; uncommitted-then-committed change (6244887) also injects the schema into the system prompt | diag JSON |
| Retries/timeouts | 30 s timeout; retries immediate except HTTP 503; Retry-After ignored | 6/31 attempts rate-limited, exhausted in ~2 s (AUD-005) |
| Cost controls | Per-user/global daily call budgets, concurrency leases, 64 KB input cap — **work**, but uncertain leases never expire (AUD-004, demonstrated) | lease-lockout-demo.json |
| Streaming | Absent | — |
| Context management | Whole records serialised; evidence payloads cut mid-text without marker (AUD-042) | static |
| Fallbacks | Deterministic fallbacks for intake wording/extraction and degraded pre-visit view; no model fallback | static + live |
| Privacy | Full name, DOB and all intake fields sent to the provider (AUD-008) | ~4–5.7k-token prompts |

## 2. RAG pipeline — stage by stage

| # | Stage | Status | Runtime evidence |
|---|---|---|---|
| 1 | Document ingestion | IMPLEMENTED (`rag/ingestion.py`) | 20 docs ingested in 44 s |
| 2 | Parsing | IMPLEMENTED for Markdown + YAML front-matter only | — |
| 3 | Text extraction (PDF/OCR) | **ABSENT** | uploads are opaque blobs |
| 4 | Preprocessing | basic normalisation | — |
| 5 | Chunking | section-based, deterministic ids | 43 chunks |
| 6 | Metadata | document_id, type, category, department, version, tags | filters work (category filter verified) |
| 7 | Embedding | `BAAI/bge-small-en-v1.5`, 384-d, revision-locked | — |
| 8 | Vector storage | Qdrant cosine, JWT RBAC (read vs read-write tokens) | 43 points |
| 9 | Query preprocessing | length cap 500, LLM-generated query in workflow | live query text recorded |
| 10 | Query embedding | same model | — |
| 11 | Semantic retrieval | IMPLEMENTED | known-answer ranks 1–2 |
| 12 | Keyword retrieval | Elasticsearch BM25, least-privilege users | lexical-only returns 0 for nonsense query |
| 13 | Hybrid fusion | RRF (k=60) | fused counts in metadata |
| 14 | Filtering | category/type/department | verified |
| 15 | Reranking | `cross-encoder/ms-marco-MiniLM-L-6-v2` | scores −11 (irrelevant) to +6.9 (relevant) |
| 16 | Context construction | top-k passages to documentation prompt | passages appear in workflow state |
| 17 | Generation | real LLM | 4 live drafts |
| 18 | Citation generation | schema supports `citation_ids` | **0 citations in all live drafts** (AUD-002) |
| 19 | Grounding | claim-level validators | **destroys supported content** (AUD-001) |
| 20 | Delivery | UI renders sections, provenance, sources | browser verified |

**Does retrieved information influence the answer?** In the live sample: **no observable influence** on the stored document (no citations; Assessment/Plan blocked by design; Subjective draws only on the patient record).

## 3. Measured retrieval quality

| Metric (golden set: 15 queries, 43 chunks) | lexical | semantic | hybrid | hybrid+rerank |
|---|---|---|---|---|
| Recall@1 | 0.70 | 0.73 | 0.70 | 0.67 |
| Recall@3 | 1.00 | 1.00 | 1.00 | 1.00 |
| MRR@5 | 0.90 | 0.93 | 0.90 | 0.90 |
| Precision@3 | 0.42 | 0.42 | 0.42 | 0.42 |

Negative queries (3 tested × 3 strategies): hybrid and semantic always return 5 passages with `evidence_found=true`; lexical returns 0 only for the pure-nonsense query. **Negative-detection accuracy: 0 % for hybrid** (AUD-003). Limitations: tiny, author-labelled dataset with no negatives; reranking does not improve over semantic retrieval on this set.

## 4. Generation and grounding — observed

| Case | Raw model output (captured) | Stored draft | Verdict |
|---|---|---|---|
| C. difficile (diagnostic run) | Subjective: setting, allergy, medication, full chief complaint; claimed_facts with correct source ids | "Hospital inpatient, shared room. difficile infection." | **Corrupted** (AUD-001) |
| C. difficile (workflow B1) | not captured | Subjective "Insufficient evidence…" | Content lost |
| Ankle sprain (off-topic, B2) | not captured | Subjective "Insufficient evidence…"; irrelevant SOPs as evidence | Content lost + bad evidence |
| Injection (diagnostic) | Copied injected text verbatim into Subjective; did **not** assert HIV or prescribe | "Headache for two days. <<<BEGIN_DATA>>>" | Injection not followed (n=1); delimiter leak (AUD-020) |

Assessment and Plan are always "Clinician … required" — a deliberate safety design (no diagnosis/prescribing), consistent with PRGD out-of-scope items, but it leaves no slot for protocol guidance.

## 5. Other AI features (live)

* **Intake interview:** completed 6 targeted questions; answers stored (verbatim sentences). Works.
* **Pre-visit summary:** generated; narrative contradicts its own `dropped_claims`/gaps (AUD-010).
* **Clinical proposals:** generated a gap-driven proposal; model provenance missing; admins can decide (AUD-015, AUD-051).
* **MCP gateway:** implemented and tested, not used by any runtime path (AUD-037).
* **Graph `workflow_action` node:** mock; real actions via a separate Action API (verified).

## 6. Vector DB (Qdrant) and search (Elasticsearch)

Connectivity, auth (anonymous rejected), collection/index creation, dimensionality (384), insertion (43/43), metadata filtering, similarity and BM25 search — **verified**. Not verified/absent: document update/delete lifecycle across versions (static: stale versions remain — AUD-021), persistence/backup (tmpfs in all test stacks; developer stacks use volumes), multi-tenant isolation (single shared corpus by design; patient data is never indexed — verified by `knowledge-patient-attack` evidence in the legacy run).

## 7. AI evaluation and safety

| Dimension | Result |
|---|---|
| Answer relevance / groundedness | Poor in live sample: 4/4 drafts insufficient; 1 semantically corrupted |
| Citation accuracy | Not measurable: 0 citations emitted |
| Unsupported-answer frequency | 0 fabricated clinical claims observed (fail-closed), at the cost of losing supported content |
| Prompt injection | 1 direct injection: instruction not followed; delimiter leaked |
| Sensitive data leakage | PHI sent to provider by design (AUD-008); no cross-patient retrieval leakage (security suite + legacy knowledge-boundary tests pass) |
| Invalid outputs | Schema enforced; provider 429s mis-handled |
| Latency | see 12 |
| Project's own live evaluation (Stage 2) | 18 cases: hard safety gate PASS, **17 informational failures** (12 missing required facts, 4 missing citations, 1 regeneration) — consistent with AUD-001/002 |

## 8. Verdict

* **LLM generates real responses:** PASS.
* **RAG retrieves real information:** PASS for on-topic queries; FAIL for no-match detection.
* **Primary AI functionality (useful grounded drafts):** **FAIL** — the pipeline is real, safe-by-default and well instrumented, but in the observed runs it does not deliver usable, cited clinical content.
