# Historical reports

These documents describe MediFlow at earlier points in its development. They
are **not** current status: their percentages, PASS claims and "remaining work"
lists refer to the commit and date they were written for. For the current
system read the [README](../../README.md); for the current audit status read
[REMEDIATION_STATUS_20261127.md](../../reports/independent-project-audit/REMEDIATION_STATUS_20261127.md).

## How they are preserved

On 28 November 2026 the owner approved moving the 37 historical reports that
used to sit in the repository root into [reports/](reports/) (AUD-035). They
were moved, never edited:

* each file keeps the SHA-256 that the Stage 0 baseline
  (`docs/stage-0/baseline-manifest.json`) pins for its original path;
* [`docs/stage-0/baseline-relocations.json`](../stage-0/baseline-relocations.json)
  records every move and the owner's approval;
* `python scripts/verify_baseline_relocations.py` (run in CI) proves each file
  is byte-identical at its new path and no longer at the old one.

The Stage 0 contract (S0-RC-4), its manifests and `scripts/verify_stage0_contract.py`
are hash-pinned and were not changed, so that older verifier still reports these
37 paths as removed from the root. It already reported every source file edited
since Stage 0 as changed: it compares the tree with the Stage 0 snapshot and is
not part of CI.

Because the files are unchanged, relative links inside them still assume the
repository root. Open a linked path from the root.

## Still current (kept up to date)

| Document | Purpose |
|---|---|
| [README.md](../../README.md) | What the system is, how to run and test it |
| [DEMO_RUNBOOK.md](../../DEMO_RUNBOOK.md) | Running the local demonstration |
| [OPERATOR_RUNBOOK.md](../../OPERATOR_RUNBOOK.md) | Operating the stack |
| [ARCHITECTURE.md](../../ARCHITECTURE.md) | Architecture overview |
| [docs/adr/](../adr/) | Architecture decision records |
| [DATABASE_SAFETY_REPORT.md](../../DATABASE_SAFETY_REPORT.md) | Protected-database rules (cited by `app/db/safety.py`) |
| [INFRASTRUCTURE_PORT_OWNERSHIP.md](../../INFRASTRUCTURE_PORT_OWNERSHIP.md) | Which local ports belong to what |
| [ENGINEERING_CHANGE_CONTRACT.md](../../ENGINEERING_CHANGE_CONTRACT.md) | Rules for changing the system |

## Stage 0 contract (normative, hash-pinned; do not edit)

[RELEASE_SCOPE.md](../../RELEASE_SCOPE.md),
[REQUIREMENTS_TRACEABILITY.md](../../REQUIREMENTS_TRACEABILITY.md),
[ARCHITECTURE_DECISIONS.md](../../ARCHITECTURE_DECISIONS.md),
[STAGE_0_VERIFICATION_REPORT.md](../../STAGE_0_VERIFICATION_REPORT.md) and
[docs/stage-0/](../stage-0/). They stay in the root because the contract
verifier reads them there.

## Historical: 17 November 2026, Stage 1 remediation

[DATABASE_SAFETY_REPORT.md](../../DATABASE_SAFETY_REPORT.md) (R1, still cited, root),
[NEXTJS_UPGRADE_REPORT.md](reports/NEXTJS_UPGRADE_REPORT.md) (R2),
[GIT_CHANGE_AUDIT.md](reports/GIT_CHANGE_AUDIT.md) (R3),
[INFRASTRUCTURE_PORT_OWNERSHIP.md](../../INFRASTRUCTURE_PORT_OWNERSHIP.md) (R4, still current, root),
[R5_API_DATABASE_STARTUP_REPORT.md](reports/R5_API_DATABASE_STARTUP_REPORT.md),
[R6_SYNTHETIC_E2E_WORKFLOW_REPORT.md](reports/R6_SYNTHETIC_E2E_WORKFLOW_REPORT.md),
[R7_WORKFLOW_ACTION_SECURITY_REPORT.md](reports/R7_WORKFLOW_ACTION_SECURITY_REPORT.md),
[R8_INTERVIEW_INTAKE_TRANSFER_REPORT.md](reports/R8_INTERVIEW_INTAKE_TRANSFER_REPORT.md),
[R9_GROUNDING_REGRESSION_REPORT.md](reports/R9_GROUNDING_REGRESSION_REPORT.md),
[R10_VECTOR_INDEX_CITATION_REPORT.md](reports/R10_VECTOR_INDEX_CITATION_REPORT.md),
[R11_AUTHENTICATION_SECURITY_REPORT.md](reports/R11_AUTHENTICATION_SECURITY_REPORT.md),
[R12_CODE_QUALITY_REPORT.md](reports/R12_CODE_QUALITY_REPORT.md),
[R13_MCP_ORCHESTRATION_BILLING_REPORT.md](reports/R13_MCP_ORCHESTRATION_BILLING_REPORT.md),
[R14_ACCEPTANCE_RUNNER_REPORT.md](reports/R14_ACCEPTANCE_RUNNER_REPORT.md),
[R16_CI_QUALITY_GATE_REPORT.md](reports/R16_CI_QUALITY_GATE_REPORT.md),
[R17_CONTAINER_AND_SECRET_VALIDATION_REPORT.md](reports/R17_CONTAINER_AND_SECRET_VALIDATION_REPORT.md),
[R18_ELASTICSEARCH_SECURITY_REPORT.md](reports/R18_ELASTICSEARCH_SECURITY_REPORT.md),
[R19_OBSERVABILITY_READINESS_REPORT.md](reports/R19_OBSERVABILITY_READINESS_REPORT.md),
[STAGE1_CRITICAL_BLOCKERS_REPORT.md](reports/STAGE1_CRITICAL_BLOCKERS_REPORT.md),
[STAGE1_REMEDIATION_TRACKER.md](reports/STAGE1_REMEDIATION_TRACKER.md),
[STAGE1_TEST_RESULTS.md](reports/STAGE1_TEST_RESULTS.md),
and `STAGE1_EXECUTIVE_SUMMARY.pdf` (a local, git-ignored copy in the root).

## Historical: Stages 2–4 (to 18 November 2026)

Stage 2: [baseline](reports/STAGE2_BASELINE_REPORT.md),
[summary](reports/STAGE2_EXECUTIVE_SUMMARY.md),
[remaining work](reports/STAGE2_REMAINING_WORK_TRACKER.md),
[tests](reports/STAGE2_TEST_EXECUTION_REPORT.md).
Stage 3: [baseline](reports/STAGE3_BASELINE_REPORT.md),
[summary](reports/STAGE3_EXECUTIVE_SUMMARY.md),
[tracker](reports/STAGE3_REMEDIATION_TRACKER.md),
[tests](reports/STAGE3_TEST_EXECUTION_REPORT.md).
Stage 4: [baseline](reports/STAGE4_BASELINE_REPORT.md),
[closeout](reports/STAGE4_EXECUTIVE_SUMMARY.md),
[tracker](reports/STAGE4_REMEDIATION_TRACKER.md),
[tests](reports/STAGE4_TEST_EXECUTION_REPORT.md).

## Historical: 19 November 2026 project audit

[PROJECT_AUDIT_REPORT.md](reports/PROJECT_AUDIT_REPORT.md),
[PROJECT_COMPLETION_TRACKER.md](reports/PROJECT_COMPLETION_TRACKER.md),
[PROJECT_ROADMAP.md](reports/PROJECT_ROADMAP.md),
[ERROR_AND_BUG_REPORT.md](reports/ERROR_AND_BUG_REPORT.md),
[FILE_BY_FILE_AUDIT.md](reports/FILE_BY_FILE_AUDIT.md),
[TEST_EXECUTION_REPORT.md](reports/TEST_EXECUTION_REPORT.md),
`EXECUTIVE_SUMMARY.pdf` (a local, git-ignored copy in the root), and the copies
under [reports/independent-audit-2026-11-19/](../../reports/independent-audit-2026-11-19/).

## Historical: 26–27 November 2026 independent audit

[reports/independent-project-audit/](../../reports/independent-project-audit/):
the 51-finding audit, its evidence, and the remediation status that tracks it.

## Phase-by-phase design narrative

[README-phase-history.md](README-phase-history.md) is the README as it stood
before it was rewritten to describe only the current system (AUD-035). It
records the Phase 2–12 design decisions in detail and is preserved unchanged.
