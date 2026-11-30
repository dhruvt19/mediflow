# Executive summary

MediFlow is a clinician-facing healthcare workflow and documentation application. Its browser interface coordinates patient records, encounters, progressive intake, appointments, AI-assisted drafts, human review, explicit local follow-up actions, and patient record extensions. PostgreSQL is the authoritative store for operational records. A separate knowledge corpus is indexed in Qdrant and Elasticsearch; authorized patient context is retrieved from relational records rather than placed in the general knowledge index.

The implementation is a modular monolith: Next.js provides the user interface and browser-facing proxy routes; FastAPI exposes the versioned business API; application services enforce domain rules; repositories perform persistence. A LangGraph workflow links intake validation, records retrieval, LLM-assisted knowledge querying, hybrid retrieval, drafting, and a human-review interrupt. The graph persists state through a PostgreSQL checkpointer.

The primary users implemented today are doctors and administrators. Doctors work within care/assignment boundaries and review clinical content. Administrators manage operational data and can inspect records, but role membership does not confer permission to execute a doctor's approved workflow action. There are no implemented nurse, receptionist, or patient-login roles in the role enum.

AI output is a draft or proposal. Workflow approval, document finalization, proposal decisions, and execution of a follow-up action are distinct operations. The graph's final action service remains mocked; the real local action service requires a subsequent explicit request. A stored communication draft is unsent text. An appointment is a PostgreSQL row, not a booking confirmed by an external hospital or calendar.

The repository represents an advanced synthetic engineering prototype with extensive tests, container definitions, safety guards, and accumulated audit evidence. This report verifies source contracts and a provider-free test selection. It does not establish clinical validity, institutional deployment acceptance, current shared-service hardening, or production readiness.

## Evidence snapshot

The source inventory records 897 relevant files after excluding dependency installations, build output, caches, private state and bulk audit archives. It parses 513 Python files without syntax errors and records 170 frontend source/style/configuration files. It identifies 30 page components, 89 backend operations across 70 URL paths, and 22 SQLAlchemy domain tables. These counts describe the inspected checkout, including pre-existing uncommitted changes; they are not counts from the last commit alone.

Fresh validation on 21 November 2026: the guarded offline runner completed with 1,395 passing tests, one explicitly deselected database-only case, and a separate 14 passing guards. Frontend validation completed with 209 passing tests in 12 files, successful TypeScript checking, and successful ESLint. No live LLM, model download, migration, application startup, database write, Docker operation, or external message was required.

The principal academic contribution is the integration of typed generation, hybrid evidence retrieval, deterministic grounding, durable review checkpoints, explicit action authorization, transactional audit records, and concurrency protection. Potential time savings and clinical benefit remain hypotheses until measured in a suitable study. No arbitrary overall completion percentage is assigned.

Evidence: `backend/app/main.py`, `backend/app/orchestration/graph.py`, `backend/app/services/workflow_action_service.py`, `backend/app/models/enums.py`, and the fresh logs under `docs/project-report/evidence/`.
