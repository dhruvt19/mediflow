# Requirements and scope

## Functional requirements and traceability

The eight main requirement families in `REQUIREMENTS_TRACEABILITY.md` cover intake, authorized records retrieval, knowledge retrieval, document drafting, human review, explicit workflow actions, access control, and auditability. The current implementation also exposes pre-visit summaries, clinical proposals, medication history, attachments, counselling and billing. The detailed source inventories in sections 10-13 describe their actual contracts.

## Current boundaries

Two staff roles are implemented. A patient is a managed record, not an authenticated patient portal user. Care-relationship rules apply to patient context; encounter-assignment rules apply to encounter-specific clinical work. Manual clinical-document types include SOAP note, consultation summary and referral letter, while the inspected workflow draft request explicitly asks for a SOAP note. Supporting an enum value does not prove every AI generation path supports that document type.

Patient attachments are opaque bounded blobs. Their presence does not implement OCR, multimodal understanding, PDF extraction, or automatic incorporation into patient facts. No source implementation of speech capture, speech recognition, text-to-speech, computer-vision inference, or VLM processing was identified. Progressive intake uses text and optional LLM interpretation of answers; it is not evidence of a voice assistant.

Billing records invoices and payments in integer minor units. It has no payment-gateway or insurance-claims integration. Local appointments have no verified external calendar synchronization. Communication output is stored as an unsent draft. Autonomous diagnosis, prescribing and treatment execution are outside the demonstrated system boundary.

## Requirements for running and validating

Python requires >=3.11 by the backend manifest; the current local interpreter used by the existing virtual environment is Python 3.12. The project provides a pinned Python version file and a Node version file, Linux runtime constraints, Docker images and frontend package lock. PostgreSQL must support the migrations, JSONB, advisory locks and `btree_gist` appointment exclusions. Qdrant and Elasticsearch are required for the real hybrid retrieval path. Local sentence-transformer model artifacts must exist before offline inference can work.

An LLM credential, compatible base URL, selected model, outbound permission and usage-control configuration are prerequisites for live generation. Unit tests deliberately use fake clients. CPU, RAM, disk, latency and concurrency capacity have not been benchmarked in this report; fixed minimum hardware numbers would be unsupported. Memory must account for both the embedding model and cross-encoder in addition to the web services and search engines.

## Feasibility and comparison

A manual-entry application can preserve records without model uncertainty but requires users to assemble and write context themselves. A generation-only assistant can draft text but needs additional access, persistence, attribution and review controls to become a record workflow. MediFlow combines those controls inside its own application. This is an architectural comparison of approaches, not a claim that named commercial systems lack them.

Technical feasibility is supported by source contracts and passing isolated tests. Operational feasibility on the intended production host, clinical usability, economic return, regulatory suitability, and organization-wide adoption remain unverified. Historical release documents contain superseded and current statements together; their scores and approvals are not adopted as this report's independent findings.
