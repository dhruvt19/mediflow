# Academic report: ten chapters

This chapter-wise material is a report-ready synthesis of the evidence sections. It does not invent an institution, student name, supervisor, certificate, experiment or external paper. Add those institutional details separately. Detailed source contracts and diagrams remain in the technical sections.

## Chapter 1 - Introduction

MediFlow is a healthcare workflow application that integrates staff-managed patient records with evidence-assisted draft documentation and explicit human review. Its motivation is the coordination of patient context, knowledge sources, generated text and downstream administrative work. The central problem is to make those transitions attributable and controlled rather than treating text completion as a finished clinical record.

The system uses scoped data retrieval, typed generation, deterministic grounding and durable checkpoints. Objectives include preserving access boundaries, surfacing missing evidence, retaining review decisions, preventing duplicate local actions and maintaining relational invariants. The demonstrated scope is a synthetic staff-facing engineering prototype. Expected outcomes are reviewable drafts and traceable local records, not autonomous clinical decisions or measured patient benefit.

## Chapter 2 - Literature review and existing approaches

The project draws on technical concepts of transactional clinical records, dense and lexical retrieval, reciprocal rank fusion, cross-encoder reranking, structured LLM outputs and human-in-the-loop workflow orchestration. In this repository these concepts are instantiated through SQLAlchemy/PostgreSQL, Qdrant/Elasticsearch, local sentence-transformer inference, a compatible LLM adapter and LangGraph checkpoints.

A manual records workflow preserves explicit human authorship but requires users to assemble context. A standalone generation tool can produce prose but needs separate record access, provenance, persistence and review mechanisms. MediFlow's design combines those responsibilities inside an application. This comparison describes approaches; it does not assert shortcomings in any named commercial EHR.

This task did not conduct an external literature search. Consequently this chapter is a source-grounded conceptual review, not a completed systematic literature review. Before university submission, verify primary research and official technical references for RAG, hybrid retrieval/reranking, clinical documentation assistance, hallucination/faithfulness evaluation and human factors. Do not invent authors, paper titles, dates, numerical findings or clinical effectiveness claims. Repository references below are verified local materials; external research remains an explicit academic coverage gap.

## Chapter 3 - Requirement analysis

Functional requirements cover typed intake, authorized history, controlled knowledge retrieval, draft production, clinician review, explicit follow-up actions, role/resource access and auditability. Extensions add pre-visit summaries, proposal decisions, medication history, attachments, counselling and billing. Non-functional requirements include bounded work, understandable failure, concurrency integrity, recoverable workflow state and source/configuration traceability.

Python, Node.js, PostgreSQL, search services and local model artifacts are software prerequisites; a compatible provider key is needed only for live generation. Hardware sizing is not measured. Technical feasibility is supported by source contracts and isolated validation. Clinical, economic and operational feasibility require a separate study and intended-environment acceptance. The current two-role scope, opaque uploads and local-only actions constrain what a demonstration can claim.

## Chapter 4 - System design and architecture

The browser communicates with Next.js proxy routes, which forward authenticated requests to FastAPI. FastAPI dependencies resolve current users and services. Domain services enforce authorization, transitions and cross-entity consistency; repositories execute relational queries. The graph composes records retrieval, knowledge querying, drafting and review. A separate explicit action API creates local follow-up resources after approval.

The relational design uses UUID/FK identity, JSONB structured state, optimistic versions and migration-defined constraints. Graph checkpoints, business rows and blobs are separate persistence domains. Diagrams in section 26 and the Mermaid directory cover architecture, frontend/backend components, data flows, ER/UML equivalents, activity, sequence and deployment structure. Their relationships are grounded in code; deployment layouts are definitions rather than a measured live topology.

## Chapter 5 - Technology stack

Next.js/React/TypeScript implement the server-rendered interface and interactive forms. FastAPI/Pydantic define HTTP and validation contracts. SQLAlchemy/psycopg/Alembic implement persistence and schema evolution. LangGraph and its PostgreSQL saver support durable workflow state. HTTPX calls a compatible provider; sentence-transformers provides local retrieval models; Qdrant and Elasticsearch support complementary retrieval branches.

Security and quality tools include PyJWT, bcrypt, pytest, Vitest/Testing Library, Ruff, Pylint, mypy, ESLint and configured CI/security scanners. Docker/Compose describe runtime boundaries; PowerShell/POSIX scripts support operations. Versions and usage status in section 5 distinguish installed, configured, indirect and unverified runtime technologies.

## Chapter 6 - Implementation

The intake module persists progressive state and validates completeness before transfer. Records retrieval assembles a scoped evidence package. The knowledge agent formulates a query, the hybrid subsystem retrieves/fuses/reranks passages, and the drafting agent requests a typed SOAP draft. Local parsing, schema checks, citation validation and patient grounding constrain candidate output. The review interrupt keeps an explicit human decision in the workflow; bounded revision retains evidence and history.

Document finalization uses the clinical-document state machine. Real follow-up actions use a separate approval/ownership gate, canonical action identity, advisory transaction lock and handler registry. Billing uses integer arithmetic and row-locked payments; file storage uses bounded atomic local blob writes. Pre-visit summaries and proposals disclose evidence gaps/conflicts, and proposal decisions do not mutate treatment records. Sections 11-13 provide exact inputs, calls, outputs and paths.

## Chapter 7 - Testing and results

Validation used the existing guarded database-free runner, TypeScript checking, ESLint and the default frontend test suite. Fresh results were 1395 backend passes with one declared DB-only deselection, 14 separate guard passes and 209 frontend passes in 12 files; all command exit codes were zero. API generation and ORM metadata extraction found 89 operations and 22 domain tables without starting services.

These results validate isolated logic, contracts and component interactions under synthetic fixtures. They do not quantify live generation quality, current retrieval relevance, real database concurrency/durability, real-browser accessibility or production operations. No accuracy, latency, cost or patient-benefit benchmark is fabricated. Historical connected/container results remain separately labeled.

## Chapter 8 - Applications, advantages and limitations

MediFlow can support a synthetic clinical-workflow demonstration from intake through source-aware draft review and local follow-up. Its architectural strengths are explicit state, reusable authorization, typed contracts, source identifiers, bounded generation, separate action authority and concurrency backstops. These are engineering properties rather than demonstrated superiority or clinical efficacy.

Limitations include a mocked graph action node, unverified live provider configuration, separate transaction boundaries, single-host quotas, process-local metrics, opaque attachments, no voice/VLM inference and incomplete present-environment acceptance. Extended scope and historical documentation drift need reconciliation before a reviewer treats all repository claims as current.

## Chapter 9 - Future scope

Immediate work should align documentation, freeze a demo baseline and capture guarded end-to-end evidence on disposable storage. Medium-term work should verify actual service exposure, hosted quality gates, identity, centralized telemetry, multi-host quotas and recoverable multi-store operation. Research extensions should evaluate retrieval calibration, grounding, reviewer correction burden and cross-run stability. Voice/OCR/multimodal features would be new systems needing new evidence, not cosmetic extensions to opaque upload storage.

## Chapter 10 - Conclusion

MediFlow demonstrates a technically substantial integration of operational records, hybrid evidence retrieval, typed model outputs, durable review state and explicitly authorized local actions. Fresh isolated validation supports the implementation's contract and unit/component behavior. Its significance is the explicit separation of evidence, generation, review and action. Clinical benefit and production readiness remain unestablished and should be evaluated through controlled connected, operational and qualified human acceptance work.

## Verified local references

1. `backend/app/main.py` - application factory and resource lifespan.
2. `backend/app/api/v1/router.py` and `docs/project-report/evidence/openapi.json` - registered HTTP contracts.
3. `backend/app/models/` and `backend/alembic/versions/` - data model and schema evolution.
4. `backend/app/orchestration/graph.py` and `runtime.py` - workflow composition/checkpointing.
5. `backend/app/llm/` and `backend/app/services/documentation_agent.py` - provider, prompts and validation.
6. `backend/app/rag/` - ingestion, hybrid retrieval and infrastructure adapters.
7. `backend/app/evaluation/` - metric contracts, gates, durability and reports.
8. `frontend/app/`, `components/`, `lib/` - interface and transport.
9. `backend/pyproject.toml`, `frontend/package.json`, lock/constraint files - dependency evidence.
10. `.github/workflows/`, Dockerfiles and Compose definitions - configured quality/runtime boundaries.
11. `docs/project-report/evidence/` - fresh source inventories, contract extracts and validation logs.

No external bibliographic reference is invented or presented as verified in this report.
