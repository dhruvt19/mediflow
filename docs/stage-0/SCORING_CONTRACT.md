# Scoring continuity and release acceptance

**Current: S0-RC-4, full Stage 0 PASS under the user's explicit sole-owner final approval.** All seven tasks remain in scope. Prior separate-stakeholder pending language is historical and superseded for this personal project's Stage 0 governance; no independent professional approval is claimed. Production/patient-data use remain BLOCKED. See [approval and governance amendment](SOLE_OWNER_APPROVAL.md).


S0-RC-2. This corrects the S0-RC-1 proposal without changing historical evidence.

## Original progress model retained

The ten independent-audit weights remain unchanged. I, E and P are evaluated independently per category; overall metric = sum(weight x accepted category score) / 100. Category scores are 0/25/50/75/100 under the original documented evidence rubric. Documentation is not feature implementation or E2E/production proof.

- Authentication and encounter-scoped RBAC: 12%.
- Patients, encounters and manual intake: 12%.
- Progressive intake and encounter transfer: 8%.
- Clinical documents, review and regeneration: 15%.
- Hybrid RAG and ingestion: 15%.
- LLM generation and grounding: 13%.
- Durable orchestration, actions and MCP: 10%.
- Audit trail and data integrity: 5%.
- Frontend workflows and usability: 5%.
- Testing, packaging and operations: 5%.

Original baseline estimates remain I=79.75%, E=66.5%, P=42.75%; they are qualified engineering planning assessments, not approved clinical/release certification. No new runtime verification or percentage increase is claimed by this closeout. Future score changes need a per-category evidence delta and reviewer, preserving the baseline comparison. A 100 category score requires every applicable mandatory criterion, including required negative/failure/operational behavior, to pass for that dimension.

## Release acceptance stays conjunctive

The existing 37 requirement rows (8 FR + 12 EXT + 17 NFR), 12 E2E scenarios and 15 production-control groups remain completeness/traceability inventories. They are not new equal-weight 37/12/15 denominators. One success cannot hide a failing subcriterion. Release PASS requires every applicable mandatory item, required domain/operational acceptance and the exact candidate/config/model/corpus evidence. NOT_APPLICABLE needs an approved rationale and an explicit baseline comparison; it cannot erase a discovered defect.

PASS/FAIL/BLOCKED/NOT_RUN/NOT_APPLICABLE and engineering preparation versus stakeholder acceptance remain separate statuses. The original master Stage 0 exit requires genuine human approvals: selecting engineering defaults does not satisfy them. No professional credential or signature is fabricated.

Machine-readable source: [scoring-contract.json](scoring-contract.json). Original supporting methodology: [audit tracker](../../reports/independent-audit-2026-11-19/PROJECT_COMPLETION_TRACKER.md).
