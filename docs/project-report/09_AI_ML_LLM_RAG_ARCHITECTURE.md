# AI, LLM, RAG and orchestration

## Model and provider integration

`LlmClient` is a protocol exposing `complete(LlmRequest) -> LlmResult`. `OpenAICompatibleLlmClient` posts a model name and system/user messages to `{base_url}/chat/completions` using HTTPX. The default settings contain a Gemini-compatible endpoint and the model string `gemini-3.8-flash`. These are source defaults, not a verified public model catalog or evidence that the configured account can call it. The adapter includes conditional Groq structured-output support and OpenCode session headers. The active private `.env` was intentionally not read, so the user's selected live provider is unknown in this report.

Test mode always chooses `FakeLlmClient`; a missing live API key produces `UnconfiguredLlmClient`, which raises a typed configuration error. There is no silent switch to fabricated clinical output. Default live timeout is 30 seconds, temperature 0.0, and at most three configured attempts. `complete_structured` clamps attempts to 1-3, parses JSON, validates a Pydantic output model, records wall-clock latency/retry metadata, and raises on exhausted failure. Fatal errors and missing configuration are not retried. Provider cooldown hints are bounded; a long cooldown is returned rather than sleeping without limit. There is no general exponential sleep for every retryable error: the inspected sleep branch specifically handles provider-unavailable hints.

The real adapter bounds prompt bytes and output tokens when usage controls are active. It classifies timeout/HTTP/status failures, refusal responses and non-stop finish reasons. Usage fields are recorded when supplied by the provider; their presence does not implement verified monetary billing or cost-per-request accounting. Prompt versions, workflow/case IDs and model metadata support traceability. Context is explicitly assembled evidence, not an unbounded chat-history memory.

## Knowledge ingestion and hybrid retrieval

The parser accepts controlled `.md` and `.txt` source files inside a resolved corpus root. Required frontmatter includes document ID, title, source, type, version, effective date, category and department. It rejects missing metadata, empty documents, duplicate IDs and paths outside the root. It does not fetch arbitrary remote URLs or ingest patient attachment blobs.

Chunking respects ATX headings, paragraphs and numbered procedure groups. Character budgets are target 1,800, minimum 400, maximum 3,200, overlap 300; comments approximate these as 450/100/800/75 tokens using four characters per token. These are character budgets, not tokenizer-enforced lengths. IDs are deterministic from source identity/version/chunk position and source references retain version and chunk index.

`SentenceTransformer` creates dense vectors using configured `BAAI/bge-small-en-v1.5`, dimension 384. Qdrant stores vector/payload data. Elasticsearch stores the corresponding lexical documents. Ingestion maintains both indexes and verifies identities/credentials through infrastructure adapters; partial replacement and consistency deserve integration/recovery tests. Source presence does not prove the current running indexes are healthy or synchronized.

The retriever normalizes the query, validates top-K and per-backend candidate limits, applies common filters, queries the selected semantic/lexical branches, fuses results and optionally reranks hybrid candidates. Defaults are top-K 5, candidate-K 20, RRF k=60 and rerank cap 20. Code maxima are 20 final results and 50 candidates per branch. A direct call without candidate-K can derive a different default; report settings and call-site defaults separately.

Reciprocal Rank Fusion adds 1/(k+rank) for each occurrence of a chunk in the ranked branch lists. It combines rank positions rather than incomparable raw vector and lexical scores. The optional `cross-encoder/ms-marco-MiniLM-L-6-v2` scores query/passage pairs and changes final ordering. Metadata records candidate counts, strategy, reranking, evidence flag, model identifiers and retrieval latency. Hybrid mode requires both backends; failure of one is surfaced instead of silently treating one-branch output as hybrid. Empty results explicitly set `evidence_found=False`. A nonempty result set alone does not establish clinical relevance or validated no-match calibration.

## Agent and graph lifecycle

The graph is START -> intake -> records retrieval -> knowledge retrieval -> documentation -> human review -> mock action -> END, with invalid intake and rejected review ending early. Records retrieval queries authorized relational context; the knowledge agent uses the LLM to formulate a structured query, then calls the retrieval application service. It does not directly hold database/search clients. The documentation agent builds bounded data blocks, sends the advertised output JSON schema and passes the result to deterministic grounding. The standard draft request explicitly asks for a SOAP note.

`human_review_node` invokes a genuine LangGraph interrupt. Pre-interrupt nodes avoid business-table side effects; checkpoint state is the durable intermediate result. Orchestration services authorize start/read/resume and persist an accepted draft through controlled business logic. Approval does not automatically finalize the ordinary clinical document. Regeneration uses a previous draft and reviewer feedback, increments a bounded attempt count (default two), retains revisions and revalidates grounding. Feedback is an instruction input, not a new authoritative patient fact.

## Grounding, proposal safety and isolation

Prompt wrappers label source content as data and separate reviewer instructions. Local checks validate citations against allowed chunks and compare patient assertions with authorized evidence, including lexical/field/negation/time considerations implemented in the grounding modules. Output schemas constrain shape, while grounding and proposal validation add semantic checks. These controls reduce defined failure classes; they do not prove universal hallucination prevention or prompt-injection immunity.

Pre-visit summaries render at most 200 evidence items and 40,000 evidence characters. Proposal evidence rendering is capped at 20,000 characters. Normalizers retain provenance, conflicts, gaps and history bounds. Generation components have no database handle or action capability. A clinical proposal decision updates its own projection and immutable decision history, not the patient's treatment record. This is a review aid, not autonomous prescribing.

MCP exposes a closed set of six read tools: patient lookup, encounter lookup/search, clinical-document lookup, patient appointments, and encounter records. Capability profiles restrict visibility and dispatch; schemas bound results and SQL statement timeout. Mutations and arbitrary SQL names are forbidden at registry construction. The main generation agents remain on their prompt/service path; the existence of MCP does not show that LLM tool calling controls the clinical graph.

## Absent capabilities and evaluation boundaries

No implemented vision-language model, image inference, OCR pipeline, speech recognition, text-to-speech, audio streaming, training pipeline, custom deep-learning architecture or fine-tuning loop was identified in the inspected application. Attachment MIME acceptance is not vision support. PyTorch/Transformers arrive through local retrieval inference dependencies rather than proving custom ML training.

Evaluation modules implement retrieval precision/recall, reciprocal rank, nDCG, grounding/citation/documentation checks, injection checks, safety hard gates, regression comparisons, provenance compatibility, repeatability summaries, latency/reliability observations and durable case-level artifacts. Live LLM/index runs are opt-in. The fresh tests here validate these mechanics and fixtures; they do not supply new live-model accuracy, clinical quality, cost, or retrieval benchmark scores. See section 16 for metric interpretation.

## Implementation-grounded pseudocode

```text
authorize actor and encounter
validate referenced intake belongs to encounter
records = retrieve scoped relational context
query = validate_schema(LLM(query_prompt(records)))
semantic = Qdrant.search(embed(query), filters, candidate_k)
lexical = Elasticsearch.search(query, filters, candidate_k)
ranked = RRF(semantic, lexical, k=60)
if hybrid and reranker configured: ranked = rerank(query, ranked[:cap])
knowledge = ranked[:top_k] with versioned source IDs
candidate = validate_schema(LLM(draft_prompt(records, knowledge)))
draft = deterministic_grounding(candidate, records, allowed_chunks)
checkpoint draft and interrupt for human decision
if approved: persist accepted draft using orchestration service
if explicit action request later: reauthorize and execute local handler
```

This pseudocode summarizes the default hybrid path; it is not a claim all calls use the same strategy or that indexes/LLM were contacted during this report.

## AI source register

| Source | Role |
| --- | --- |
| `backend/app/llm/citation_grounding.py:1` | Citation resolution, topic relevance, and semantic support are separate checks. |
| `backend/app/llm/client.py:1` | OpenAI-compatible HTTP LLM client and factory. |
| `backend/app/llm/fact_assertion.py:1` | Deterministic clinical assertion extraction and fact classification. |
| `backend/app/llm/fake.py:1` | Deterministic LLM stand-in for the default test suite. |
| `backend/app/llm/grounding.py:1` | Domain and citation validation for documentation drafts. Enforced in code. |
| `backend/app/llm/json_parse.py:1` | Extract a JSON object from model text. Retries handle parse failures. |
| `backend/app/llm/observability.py:1` | LLM execution logs without secrets or full patient records. |
| `backend/app/llm/output_contract.py:1` | Provider-specific wire contracts; local Pydantic validation stays authoritative. |
| `backend/app/llm/patient_grounding.py:1` | Deterministic prose support from already-authorized patient record content. |
| `backend/app/llm/prompts.py:1` | Versioned prompt text. Business/authorization rules are enforced in code. |
| `backend/app/llm/schemas.py:1` | Pydantic models for LLM structured output (not API response schemas). |
| `backend/app/llm/structured.py:1` | Complete an LLM call, parse JSON, and validate a Pydantic model with retries. |
| `backend/app/llm/types.py:1` | Typed LLM request/response objects. No provider-specific sampling fields. |
| `backend/app/orchestration/contracts.py:1` | Seam interfaces (spec Section 34) that mock services implement in |
| `backend/app/orchestration/graph.py:1` | Composition root for the workflow graph. |
| `backend/app/orchestration/identifiers.py:1` | Deterministic mapping between a Phase 2 encounter and its Phase 3 |
| `backend/app/orchestration/mocks.py:1` | Deterministic, side-effect-free mock implementations of the Phase 3 |
| `backend/app/orchestration/nodes.py:1` | LangGraph node functions (spec Section 33: nodes stay thin). |
| `backend/app/orchestration/runtime.py:1` | Process-scoped LangGraph runtime (spec Sections 9, 10, 53). |
| `backend/app/orchestration/state.py:1` | Typed LangGraph orchestration state for the workflow graph. |
| `backend/app/rag/chunking.py:1` | Deterministic semantic-aware markdown chunking. |
| `backend/app/rag/cli.py:1` | CLI for knowledge index init, ingest, retrieve, and evaluation. |
| `backend/app/rag/contracts.py:1` | Substitution boundaries for Phase 5 retrieval components. |
| `backend/app/rag/embeddings.py:1` | Embedding adapter. Model loading is lazy so Phase 1-4 tests stay fast. |
| `backend/app/rag/evaluation.py:1` | Reproducible retrieval metrics: Precision@K, Recall@K, MRR@K. |
| `backend/app/rag/filters.py:1` | Application-side metadata filter validation. |
| `backend/app/rag/fusion.py:1` | Reciprocal Rank Fusion (RRF) over heterogeneous retrievers. |
| `backend/app/rag/hybrid.py:1` | Hybrid retrieval: semantic + BM25 -> RRF -> optional rerank -> top-K. |
| `backend/app/rag/ids.py:1` | Deterministic chunk identifiers. |
| `backend/app/rag/infrastructure/elasticsearch_repository.py:1` | Elasticsearch BM25 adapter. Vendor SDK types stay inside this module. |
| `backend/app/rag/infrastructure/health.py:1` | Privacy-safe classification of vendor health failures. |
| `backend/app/rag/infrastructure/qdrant_repository.py:1` | Qdrant adapter. Vendor SDK types stay inside this module. |
| `backend/app/rag/ingestion.py:1` | Repeatable ingestion: parse -> chunk -> embed -> upsert both indexes. |
| `backend/app/rag/models.py:1` | Typed documents, chunks, filters, and retrieval results for Phase 5. |
| `backend/app/rag/parsing.py:1` | Parse a controlled markdown corpus from the local filesystem. |
| `backend/app/rag/query.py:1` | Deterministic query preparation. No LLM rewriting or expansion. |
| `backend/app/rag/reranker.py:1` | Local cross-encoder reranker. Isolated from fusion and backends. |
| `backend/app/rag/retrievers.py:1` | Semantic (Qdrant) and lexical (Elasticsearch BM25) retrievers. |
| `backend/app/rag/runtime.py:1` | Process-scoped RAG clients (Qdrant, Elasticsearch, embedding, reranker). |
