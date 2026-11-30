# Project introduction

MediFlow is a clinician-facing healthcare workflow and documentation application. Its browser interface coordinates patient records, encounters, progressive intake, appointments, AI-assisted drafts, human review, explicit local follow-up actions, and patient record extensions. PostgreSQL is the authoritative store for operational records. A separate knowledge corpus is indexed in Qdrant and Elasticsearch; authorized patient context is retrieved from relational records rather than placed in the general knowledge index.

The implementation is a modular monolith: Next.js provides the user interface and browser-facing proxy routes; FastAPI exposes the versioned business API; application services enforce domain rules; repositories perform persistence. A LangGraph workflow links intake validation, records retrieval, LLM-assisted knowledge querying, hybrid retrieval, drafting, and a human-review interrupt. The graph persists state through a PostgreSQL checkpointer.

The primary users implemented today are doctors and administrators. Doctors work within care/assignment boundaries and review clinical content. Administrators manage operational data and can inspect records, but role membership does not confer permission to execute a doctor's approved workflow action. There are no implemented nurse, receptionist, or patient-login roles in the role enum.

AI output is a draft or proposal. Workflow approval, document finalization, proposal decisions, and execution of a follow-up action are distinct operations. The graph's final action service remains mocked; the real local action service requires a subsequent explicit request. A stored communication draft is unsent text. An appointment is a PostgreSQL row, not a booking confirmed by an external hospital or calendar.

The repository represents an advanced synthetic engineering prototype with extensive tests, container definitions, safety guards, and accumulated audit evidence. This report verifies source contracts and a provider-free test selection. It does not establish clinical validity, institutional deployment acceptance, current shared-service hardening, or production readiness.

## Background and motivation

The code addresses the practical coordination problem of turning a visit's intake and existing records into attributable documentation and deliberate follow-up work. Patient identity, past encounters, current symptoms, guideline passages, draft revisions, and decisions are represented separately. This separation matters because a plausible sentence is not equivalent to a recorded patient fact, and generation must not silently become a clinical or administrative action.

MediFlow makes these transitions explicit. Typed input is validated; scoped records form the patient context; retrieved knowledge retains document/chunk identifiers; the model returns a structured draft; grounding checks compare claims against the allowed evidence; the clinician reviews the result. Human review persists an accepted draft through a service boundary, while the ordinary clinical-document state machine controls submission and finalization.

The repository does not establish the author's personal reasons for starting the project. The motivation above is an interpretation of the implemented workflows, not a historical account or a measured statement about a particular hospital. Source: `backend/app/services/documentation_agent.py`, `backend/app/services/records_retrieval_service.py`, `backend/app/llm/grounding.py`, and `backend/app/services/clinical_document_service.py`.
