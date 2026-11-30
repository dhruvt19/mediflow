# Presentation and viva preparation

## Simple explanation

MediFlow helps staff organize a visit and prepare documentation from records they are allowed to see. It can search a separate knowledge collection and ask a language model for a structured draft. The software checks the draft, and a doctor reviews it. Follow-up work is created only through a separate explicit action. A draft, a final document and a sent message are different things; the project does not send those messages automatically.

## Technical explanation

The Next.js App Router interface uses a cookie-backed server proxy to FastAPI. Dependency injection resolves the active principal and application services. Services scope relational context and enforce transitions; repositories use PostgreSQL constraints and locking. LangGraph checkpoints a typed clinical drafting workflow. Query formulation, hybrid retrieval, structured generation and deterministic grounding precede a genuine human-review interrupt. A subsequent gated action service uses canonical identities, advisory locks and transactional auditing for local side effects.

## Five-minute presentation

0:00-0:45: State the documentation coordination problem, intended staff and synthetic scope.

0:45-1:30: Show browser -> Next.js -> FastAPI -> PostgreSQL and the separate knowledge stores.

1:30-2:30: Walk through intake, scoped records, hybrid retrieval and a grounded draft. Explain the source identifiers and missing-evidence behavior.

2:30-3:30: Show human review, accepted draft versus final document, and the separate explicit local action.

3:30-4:15: Explain idempotency, version guards, audit records and bounded model calls.

4:15-5:00: Report the actual fresh tests and state the live/clinical/production limits and next experiment.

## Ten-minute presentation

0:00-1:00: Problem, objectives and user roles. 1:00-2:00: Architecture and transaction boundaries. 2:00-3:00: Data model and access rules. 3:00-4:30: Corpus ingestion, semantic/lexical retrieval, RRF and reranker. 4:30-5:30: Structured outputs, grounding and evidence gaps. 5:30-6:30: Checkpointed review/regeneration and document lifecycle. 6:30-7:30: Explicit local actions, billing/files and concurrency controls. 7:30-8:30: Fresh validation and evaluation architecture. 8:30-9:30: Honest limitations and proposed benchmark. 9:30-10:00: Contribution and discussion.

## Project-specific viva questions and answers


### 1. What is MediFlow?

A staff-facing healthcare workflow application that combines structured records, evidence retrieval, draft generation, human review and explicit local follow-up actions.

### 2. What problem does it address?

It coordinates the movement from authorized intake/history and knowledge passages to attributable documentation and deliberate follow-up work.

### 3. Who are its users?

The implemented roles are doctor and admin. Patients are managed records rather than authenticated portal accounts.

### 4. What architectural style is used?

A modular monolith with a Next.js frontend/proxy, FastAPI HTTP boundary, domain services, repositories and relational persistence.

### 5. Why separate services from routes?

Routes handle HTTP; services own authorization and business transitions so the same rules can be reused and tested outside HTTP.

### 6. Why use repositories?

They centralize scoped SQLAlchemy queries and persistence mechanics instead of mixing SQL logic into every route.

### 7. How does login reach the backend?

The Next.js proxy converts email/password JSON to the form-encoded username/password request expected by the backend login.

### 8. Where is the browser token stored?

In an HttpOnly SameSite=Lax cookie, marked Secure in production; server code forwards it as a bearer token.

### 9. Does the frontend trust JWT role claims?

Current-user resolution asks the backend users/me endpoint, which validates the token and current active user record.

### 10. How are passwords stored?

The password module uses bcrypt hashes rather than plaintext passwords.

### 11. What is the patient access rule?

Admins can read patient context; doctors need the documented care relationship implemented through assigned encounters or non-cancelled appointments. Encounter-specific work may be stricter.

### 12. What prevents IDOR?

Parent-resource scoping and current actor authorization run before returning or mutating data; invisible IDs can use the same not-found response as absent IDs.

### 13. Which database is authoritative?

PostgreSQL stores operational records; graph checkpoints use PostgreSQL as a separate persistence boundary.

### 14. How many ORM tables were extracted?

Twenty-two domain tables. Library-managed checkpoint tables are additional and are not counted as ORM domain entities.

### 15. What is JSONB used for?

Structured content and persisted progressive interview state, while relational columns anchor identity and ownership.

### 16. What is optimistic concurrency?

A mutation checks the expected record version in an atomic update; a stale writer receives a conflict instead of overwriting newer state.

### 17. How are appointment overlaps prevented?

Application validation is backed by a PostgreSQL GiST exclusion constraint in migrations, so concurrent writers cannot rely only on a prior SELECT.

### 18. Why store money as integers?

Minor-unit integers avoid binary floating-point rounding drift. Server logic derives invoice totals and balances.

### 19. How are concurrent payments handled?

Billing locks the invoice row, checks the balance, appends a payment and updates the aggregate within a transaction, with DB checks as a backstop.

### 20. What is HTTP idempotency?

A caller/endpoint/key-bound request fingerprint and stored response avoid repeating the same mutation; changed payload under the same key conflicts.

### 21. Is action idempotency the same as HTTP idempotency?

No. Action identity also canonicalizes workflow, type and parameters and uses a unique logical execution plus advisory locking.

### 22. What happens when an action fails?

An execution can return HTTP 200 with status failed. The client must inspect the body; failure does not undo an already approved clinical document.

### 23. Does workflow completion send a message?

No. The graph action is mocked; explicit local actions can create an unsent communication draft but do not send external messages.

### 24. What are the document states?

Drafted, pending_review, finalized and rejected. Rejected can reopen to drafted; finalized is terminal.

### 25. Is graph approval document finalization?

No. Graph approval persists an accepted draft through orchestration; the ordinary document state machine controls finalization separately.

### 26. What does LangGraph provide?

Typed workflow nodes, conditional edges, checkpoint-backed execution and a genuine human-review interrupt.

### 27. What is the default graph sequence?

Intake validation, records retrieval, knowledge retrieval, documentation, human review and the mock action node, with failure/rejection exits.

### 28. Why keep pre-review nodes free of business writes?

Interrupted nodes can run again on resume; minimizing business side effects reduces duplicate-write risk during replay.

### 29. Are checkpoints and business rows one transaction?

No. They use separate boundaries, requiring explicit recovery/reconciliation logic and connected durability tests.

### 30. Which LLM provider is active?

The source default is a Gemini-compatible endpoint and configured model string; the private runtime selection and live availability were not inspected.

### 31. How is a provider selected?

Settings supply provider, compatible base URL, model, credential, timeout and parameters to the adapter factory.

### 32. What happens with no LLM key?

Outside tests the factory selects an unconfigured client that raises an explicit error. It does not silently fabricate output.

### 33. How are tests kept offline?

Test mode uses fake LLM clients; the audited runner clears live flags/keys, uses dummy DB targets and installs offline guards.

### 34. How is generated JSON validated?

The structured wrapper parses JSON and validates a Pydantic output DTO before deterministic grounding.

### 35. How many LLM attempts are allowed?

The wrapper clamps attempts to one through three, with typed retryable failures and immediate fatal/configuration failure.

### 36. Does schema-valid output mean factual output?

No. Shape validation and evidence grounding solve different problems, and neither substitutes for clinical review.

### 37. What is RAG here?

Controlled knowledge files are chunked/indexed, retrieved for a generated query, and passed as allowed evidence to the drafting model.

### 38. What files are ingested into the corpus?

Controlled Markdown/text files with required frontmatter inside the permitted corpus root; patient attachments are not ingested.

### 39. What are the chunk budgets?

Target 1800, minimum 400, maximum 3200 and overlap 300 characters; token counts in comments are approximations.

### 40. Which embedding model is configured?

BAAI/bge-small-en-v1.5 with 384 dimensions. The report did not download or rerun the model.

### 41. Why use two search systems?

Qdrant supplies dense semantic candidates and Elasticsearch lexical candidates, which are combined by rank.

### 42. How does RRF work?

Each branch contributes 1/(k+rank) for a chunk; the contributions are summed, avoiding direct comparison of incompatible raw scores.

### 43. Which reranker is configured?

cross-encoder/ms-marco-MiniLM-L-6-v2, applied optionally to a bounded hybrid candidate set.

### 44. What happens when one hybrid backend fails?

The request surfaces a backend failure instead of silently labeling single-branch retrieval as full hybrid.

### 45. What does evidence_found mean?

It records whether passages were returned. Nonempty retrieval still needs relevance and no-match evaluation.

### 46. How are citations checked?

The grounding layer compares output references to the allowed retrieved chunk/source identifiers and validates support through local rules.

### 47. Can reviewer feedback create a patient fact?

No. Revision prompts separate feedback instructions from authoritative records and retrieved evidence, then rerun grounding.

### 48. What is the regeneration limit?

The settings default allows two bounded documentation regenerations, with server-side policy and revisions.

### 49. What does MCP expose?

A closed, capability-scoped set of six read tools for patient/encounter/document/appointment records; arbitrary SQL and mutations are forbidden.

### 50. Do generation agents execute arbitrary tools?

The inspected default agents use bounded prompt/service calls. MCP existence does not establish arbitrary LLM-directed tool execution.

### 51. What do clinical proposals change?

Generation stores review-only proposals; a decision updates the proposal projection and immutable decision/audit history, not patient treatment state.

### 52. Are uploads understood by AI?

No. The current attachment module stores opaque bounded blobs and metadata; no OCR/VLM extraction was identified.

### 53. Is voice interaction implemented?

No speech capture, recognition, synthesis or streaming implementation was identified in the application.

### 54. What metrics are implemented?

Retrieval precision/recall, reciprocal rank, nDCG, grounding/citation/safety checks, reliability/latency summaries and regression/stability reports.

### 55. What tests passed freshly?

1395 offline backend tests plus 14 guards, 209 frontend tests, TypeScript checking and ESLint; one DB-only backend case was deselected.

### 56. Does that prove production readiness?

No. Connected workflows, current deployment exposure, load/recovery, live-model quality and qualified clinical acceptance remain separate evidence requirements.

### 57. How are traffic limits coordinated?

A persistent SQLite-backed admission store shares quotas across workers on one host. Independent hosts do not automatically share that quota.

### 58. What are the observability limits?

Counters and duration totals are process-local. No cluster totals, centralized alerting or durable distributed tracing is established by those counters.

### 59. What is the strongest technical contribution?

The integration of typed generation, evidence provenance, durable human review and separately authorized transactional local actions, rather than generation alone.

### 60. What should be studied next?

No-match calibration, retrieval/reranker ablation, unsupported-fact rates, clinician correction burden, connected crash recovery and target deployment behavior.
