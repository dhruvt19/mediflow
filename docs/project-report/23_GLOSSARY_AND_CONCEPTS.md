# Glossary and concepts

| Term | Project-specific explanation |
| --- | --- |
| API | A defined HTTP interface between components. MediFlow versions backend routes under /api/v1. |
| ASGI | Python asynchronous server gateway interface used by FastAPI/Starlette/Uvicorn. |
| App Router | Next.js file-based routing using layouts, pages and route handlers. |
| Authentication | Determining the active user from credentials or a signed token. |
| Authorization / RBAC | Checking whether that user may perform the operation; role admission and resource scoping are separate checks. |
| IDOR | Insecure direct object reference: using an identifier to access another user's resource without a proper authorization check. |
| JWT | Signed JSON Web Token used as an expiring bearer credential. |
| HttpOnly / SameSite / Secure | Cookie flags restricting JavaScript access, cross-site sending behavior and transport to HTTPS in production. |
| CORS | Browser-origin access policy configured on the backend. |
| CSRF | Cross-site request forgery; a separate browser request threat requiring validation of actual request/session behavior. |
| ORM | Object-relational mapper; SQLAlchemy maps classes and queries to PostgreSQL. |
| DTO / schema | Typed data contract for requests, responses or model-generated output, principally Pydantic here. |
| UUID / foreign key | A record identifier / database reference linking one table to another. |
| JSONB | PostgreSQL binary JSON data type used for structured workflow/interview content. |
| Migration | Versioned database schema change, managed by Alembic. |
| Transaction | A set of database changes committed or rolled back together. |
| Optimistic concurrency | Expected-version updates that detect stale writers. |
| Row lock | Database lock used to serialize conflicting operations such as payments on one invoice. |
| Advisory lock | Application-keyed PostgreSQL lock used to serialize the same logical action. |
| Exclusion constraint / GiST | Database mechanism used to reject overlapping active appointment ranges. |
| Idempotency | Repeating a logical request without repeating a successful mutation. |
| Canonical fingerprint | Deterministic normalized representation/hash used to identify a request or logical action. |
| Audit trail | Attributable records of decisions and mutations, protected against ordinary update/delete paths. |
| Minor units | Exact integer currency units, such as cents, used instead of floating-point money. |
| LLM | Large language model called through a compatible HTTP adapter to transform authorized context into structured candidate text. |
| Prompt / system instruction | Task/context text sent to a model / higher-priority instruction text supplied by the application. |
| Prompt injection | Untrusted data attempting to redirect model behavior beyond its intended task. |
| Structured output | Generated JSON constrained and validated against an application schema. |
| Grounding / faithfulness | Checking that a claim is supported by allowed evidence; schema validity alone does not establish it. |
| Hallucination | Unsupported generated assertion; the project has defined checks but no universal prevention guarantee. |
| RAG | Retrieval-augmented generation: retrieve evidence and supply it to the generation step. |
| Corpus / chunk | Controlled source collection / smaller versioned text unit used in retrieval. |
| Embedding | Numeric representation of text used for semantic similarity. |
| Vector database | Store/search service for embeddings, Qdrant in this project. |
| BM25 / lexical retrieval | Term-based relevance retrieval represented by the Elasticsearch branch. |
| Hybrid retrieval | Combining semantic and lexical candidate lists. |
| RRF | Reciprocal Rank Fusion, summing 1/(k+rank) contributions to combine ranked lists. |
| Cross-encoder reranker | Model that scores query/passage pairs to refine a bounded candidate ordering. |
| Top-K / candidate-K | Number of final returned passages / number of candidates requested from each backend. |
| Provenance / citation | Identity and origin of evidence / reference from a claim or output to that evidence. |
| Precision / recall | Measures of retrieved relevance and relevant-evidence recovery, with explicit denominator contracts. |
| MRR / nDCG | Ranking measures emphasizing the first relevant result / graded relevance at higher ranks. |
| Checkpoint / interrupt | Durable graph state / a workflow pause waiting for an explicit human decision. |
| Human in the loop | An explicit human review boundary before accepted output or authorized action. |
| MCP / capability profile | Model Context Protocol tool interface / explicit subset of tools allowed for a caller profile. |
| Protocol / dependency injection | A typed behavior interface / supplying implementations rather than hardcoding them inside consumers. |
| Fake / mock | Controlled test or placeholder implementation; not evidence of a live provider or real side effect. |
| Middleware | Request/response processing around endpoint execution, such as traffic and payload bounds. |
| Rate limit / lease | Work-admission quota / reserved concurrency slot with defined lifecycle. |
| Liveness / readiness | Whether the process responds / whether selected dependencies and admission state can serve requests. |
| CI/CD | Automated quality/release pipelines; configured workflows are not proof of a completed hosted execution. |
| Container / Compose | Packaged process environment / multi-service runtime definition. |
| RPO / RTO | Recovery-point and recovery-time objectives; no new production achievement was measured here. |
| VLM / OCR / STT / TTS | Vision-language model, optical character recognition, speech-to-text and text-to-speech; not implemented features of the inspected application. |
