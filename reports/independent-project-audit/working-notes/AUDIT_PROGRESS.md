# Independent audit — progress checklist (persistent state)

Audit start: 2026-11-26. Auditor: Claude Code (Opus 5.5). Branch `codex/stage-2-evidence-closeout` @ `9579ca9`.
Working tree preserved: 11 modified + 5 untracked paths from prior Codex work (not modified by audit).

## Protected resources (DO NOT TOUCH)
- PostgreSQL 127.0.0.1:5543 (`mediflow-phase12-test-pg`, protected per README) — exited.
- PostgreSQL 127.0.0.1:5545 (`mediflow-recovery-20261102`) — developer `.env` DATABASE_URL target. Running. Do not mutate.
- PostgreSQL 127.0.0.1:5544 (`mediflow-demo-pg`) — running. Do not mutate.
- Native Windows PostgreSQL on 0.0.0.0:5432 (PID 10696) — not ours.
- `mediflow-elasticsearch` 9200, `mediflow-qdrant`, `mediflow-sonarqube` 9000 — running shared services. Read-only at most.
- `secrets/` and `backend/.env*` — never print values.
- Developer provider quota store `backend/.runtime/traffic-control.sqlite3` — do not re-initialize.

## Concurrency note (17:33–17:42)
A peer session ("Stage 2 evidence closeout") checked out `claude/presentation-walkthrough-fixes` and committed the
previously uncommitted diff as 6244887, 5f10934, 5c8935c, 92b68c4, plus Sonar fix 616edc4 (10 lines, 3 frontend files), pushed as PR #4.
Audit target = HEAD 616edc4. Backend code identical to what was tested; frontend checks to be re-run on 616edc4.
Peer notified (SendMessage) not to stage reports/independent-project-audit/ or reports/ci/independent-audit/.

## Test findings so far
- Legacy DB-backed tests (never in CI): 1303 tests, 1295 pass, 2 fail, 6 skip.
  - test_traffic_integration::...concurrent_duplicates... fails 5/5: TEST DEFECT — both "concurrent" sessions are bound to the
    fixture's single shared connection (db_session.get_bind()), so the 2nd INSERT sees the 1st's uncommitted placeholder and
    returns 409 replay_in_progress. Product cross-connection behaviour must be verified live.
  - security_adversarial/test_instruction_workflow::... needs `phase12_storage` fixture (phase12_e2e.fixtures plugin) — orphaned:
    not in offline manifest, not in any CI suite, cannot run under tests/conftest. Re-run with plugin pending.

## Phase status — AUDIT COMPLETE (2026-11-26 ~19:05 IST)
- [x] P0 git state / handover review
- [x] P1 inventory (subagents: backend core, AI/RAG, frontend -> working-notes/*.md)
- [x] P3 execution: offline 1,442; legacy DB 1,295/2/6; acceptance 256; orphan 1; scripts 36; frontend 213; live stack E2E + browser; 31 live LLM calls
- [x] P4-P13 audits (reports 02-13)
- [x] P14-P17 scoring (I 79.8 / E 64.0 / P 38.4), issue register (51: P0 1, P1 11, P2 27, P3 12), roadmap (31 tasks, 143 pd), deliverables 00-18 + COMPLETE + machine-readable + PDF
- [x] Cleanup: audit containers/volume removed, servers stopped, browser tab closed; developer quota store unchanged (3 leases); peer session's stage2-ephemeral containers (3684e257…) left untouched
- Structured source of truth for 08/14/15/16 + JSON/CSV: scratchpad audit_data.py + render.py (regenerate if issues change)

## Key observations so far
- 145 test files under backend/tests; only 49 are in the offline manifest; the 4 CI acceptance suites add ~6 more. ~88 DB-backed legacy test files (auth, rbac, patients, encounters, billing, intake, idempotency, audit...) are NOT executed in CI.
- Uncommitted diff adds an LLM output-schema injection to every structured call (structured.py) and an empty-extraction fallback (intake_questioning.py); its new tests live in tests/test_intake_questioning.py which is NOT in the offline manifest.

## Commands log
See ../evidence/COMMAND_LOG.md
