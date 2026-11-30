# Git change audit (Stage 1, R3)

Date: 17 November 2026. Branch `master`, HEAD `7304737` ("chore: shorten pylint guard comments on RBAC-protected list routes"), level with `origin/master`.

**Commit authorization: granted at 12:19 IST and executed.** At first the user chose "produce the commit plan only". They then approved the eight-commit plan, including the SonarQube slice and the prior audit reports. The eight commits are local on `master`. Nothing was pushed, reset, cleaned, stashed, or amended. See "Execution record" below. The classification sections describe the tree as it was before the commits.

## Inspection commands (all read-only)

`git rev-parse --abbrev-ref HEAD`, `git log --oneline -n 15`, `git status --short`, `git status -sb`, `git status --ignored --short`, `git diff --name-only --diff-filter=M|D|AM`, `git diff --cached --name-only`, `git diff --shortstat`, `git ls-files --others --exclude-standard`, `git check-ignore -v`, `git diff -- .gitignore docker-compose.yml frontend/package.json frontend/next.config.mjs frontend/next-env.d.ts`.

## Working-tree totals

| State | Count | Notes |
|---|---:|---|
| Modified tracked | 162 | 164 files changed in total, +6,247 / −2,112 lines including the deletions. 160 were modified before this session. Stage 1 added `backend/alembic/env.py` and `backend/tests/conftest.py`, and edited the already-modified `backend/app/orchestration/runtime.py`, `frontend/package.json` and `frontend/package-lock.json` |
| Deleted tracked | 2 | `frontend/app/dashboard/logout-button.tsx` and `role-actions.tsx`. Replaced by `frontend/components/layout/LogoutButton.tsx` and `Sidebar.tsx` |
| Untracked (expanded) | 973 at classification time | 814 under `audit/` and 159 elsewhere. (The first version of this audit said 834 and 139. The split was wrong, though the total was right.) The Stage 1 reports and PDF written afterwards add 8 more at the root |
| Staged | 0 | |

## Secret scan

Scope: every untracked and modified file (1,135 paths). Two methods were used:

1. **Literal match against the real local secrets.** The values of `LLM_API_KEY`, `JWT_SECRET_KEY`, `TRAFFIC_KEY_SECRET`, and the database password in `backend/.env` were loaded in memory and searched for byte-for-byte in every candidate file. They were never printed. **0 files matched.**
2. **Generic patterns.** Groq `gsk_`, OpenAI-style `sk-`, Google `AIza`, PEM private keys, three-part JWTs, and PostgreSQL URLs with a non-placeholder password. 2 files matched, and both are benign:
   - `audit/2026-11-17/stage1/offline-pytest-stage1.xml` contains the fake test constant `Pr0tected-Not-A-Real-Password` in a parametrized test ID.
   - `audit/2026-11-02/evidence/python-security-before.json` contains a forged HS256 token signed with an empty key, kept as attack evidence in a security report. It is not a credential, but it is another reason to keep `audit/` out of version control.

The tracked templates `.env.example`, `backend/.env.example` and `frontend/.env.example` contain only documented placeholders (`change-me`, empty keys). `run-sonar-scan.ps1` reads `SONAR_TOKEN` from the environment and shows only `sqa_...` as an example.

Already ignored and confirmed by `git check-ignore -v`: `.env`, `backend/.env`, `backend/.env.test`, `frontend/.env.local`, `backend/.venv/`, `backend/.runtime/` (traffic-control and provider-quota SQLite; this rule is itself part of the uncommitted `.gitignore` diff), `backend/data/evaluation/runs/` (raw evaluation runs), `backend/.pgdata/`, `frontend/.next/`, `frontend/tsconfig.tsbuildinfo`, `.vscode/`, `.ruff_cache/`, `MediFlow_PRGD (2).docx`.

## Classification

### A. Production source code (commit)

| Area | Modified | Untracked |
|---|---|---|
| `backend/app/api` | 17 endpoint and helper files | — |
| `backend/app/core` | `config.py`, `exceptions.py`, `logging.py`, `middleware.py` | `observability.py`, `payload_limits.py`, `traffic.py`, `traffic_middleware.py`, `validation_errors.py` |
| `backend/app/db` | — | `safety.py` (**Stage 1 R1**) |
| `backend/app/evaluation` | `cli.py`, `live_llm.py`, `paths.py`, `runner.py`, `datasets/authoring/{__init__,insufficiency}.py` | `durability.py`, `durable_llm.py`, `publication.py`, `datasets/authoring/live_evidence_revision.py` |
| `backend/app/llm` | 10 modules | `citation_grounding.py`, `output_contract.py`, `patient_grounding.py` |
| `backend/app/{mcp,orchestration,rag,repositories,schemas,security,services,workflow_actions}` and `main.py` | 41 files (`orchestration/runtime.py` includes the Stage 1 R1 guard call) | `schemas/billing_policy.py`, `schemas/resource_budgets.py` |
| `backend/app` top level | `main.py` | `provision_admin.py`, `usage_controls.py` |
| `backend/alembic/env.py` | **Stage 1 R1** guard | — |
| `backend/pyproject.toml`, `backend/constraints-security.txt` | dependency pins | `constraints-security.txt` |
| `frontend/app` | 20 pages and route handlers, plus 2 deletions | `api/workflows/**` (2), `dashboard/documents/page.tsx`, `dashboard/layout.tsx`, `error.tsx` |
| `frontend/components` | 8 | `layout/*` (5), `patient/PatientContextHeader.tsx`, `ui/*` (4), `workflow/*` (3) |
| `frontend/lib` | 9 | 9 modules, plus `billing-policy.json` (policy constants, no secrets) |
| `frontend/package.json`, `package-lock.json`, `next.config.mjs` | **Stage 1 R2** 16.4.6, plus earlier `lucide-react` and `allowedDevOrigins` | — |

### B. Configuration templates (commit)

`.env.example`, `backend/.env.example`, `frontend/.env.example` (placeholders only), `.gitignore` (adds `backend/.runtime/`), and `docker-compose.yml` (adds the SonarQube service; see G). `backend/.env.test.example` is unchanged and tracked.

### C. Tests and fixtures (commit)

- `backend/tests`: 29 modified, plus 37 untracked, including `security_adversarial/` (11) and **`test_database_safety.py` (Stage 1 R1)**. `backend/tests/conftest.py` is modified by **Stage 1 R1**.
- `backend/phase12_e2e/` (27 files: guarded acceptance harness and its README) and `backend/workflow_recovery_tests/` (6). These are test infrastructure the guard design depends on.
- `frontend/tests`: 3 modified, 7 untracked.
- `backend/data/evaluation/baselines/mediflow_ai_eval-1.4.0.json` (71 KB), `datasets/mediflow_ai_eval/1.4.0/dataset.json` (941 KB), and `regression/known_failures-1.4.0.json` (41 KB). These are synthetic evaluation fixtures. They contain no `choices`, `completion` or `raw_response` keys. `tests/test_evaluation_current_baseline.py` loads the baseline.

### D. Documentation (commit, possibly as a separate slice)

- `docs/`: 2 modified, 22 untracked (MF-03…MF-45, Phase 12 closeout, dependency remediation, observability). `docs/implementation-progress.md` (142 KB) and `docs/project-audit-2026-10-21.md` (89 KB) are large but plain text. `README.md` is modified.
- Stage 1 reports at the root: `STAGE1_CRITICAL_BLOCKERS_REPORT.md`, `INFRASTRUCTURE_PORT_OWNERSHIP.md`, `DATABASE_SAFETY_REPORT.md`, `NEXTJS_UPGRADE_REPORT.md`, `GIT_CHANGE_AUDIT.md`, `STAGE1_TEST_RESULTS.md`, `STAGE1_REMEDIATION_TRACKER.md`.
- Prior audit reports at the root: `ARCHITECTURE.md`, `ERROR_AND_BUG_REPORT.md`, `FILE_BY_FILE_AUDIT.md` (126 KB), `PROJECT_AUDIT_REPORT.md`, `PROJECT_COMPLETION_TRACKER.md`, `PROJECT_ROADMAP.md`, `TEST_EXECUTION_REPORT.md`.

### E. Generated artifacts (do not commit)

- `backend/pylint_report.txt` (Pylint output).
- `sonar-report.md` (scanner output, regenerable with `run-sonar-scan.ps1`).
- `EXECUTIVE_SUMMARY.pdf` and `STAGE1_EXECUTIVE_SUMMARY.pdf`, binary renders of Markdown or HTML that already exist. Commit them only if the team wants PDFs in the repository.
- `frontend/next-env.d.ts` is tracked, but Next regenerates it on every command: `.next/types` after `build`, `.next/dev/types` after `dev`. It will keep reappearing as modified. Next.js's own `create-next-app` template ignores it. Proposal: `git rm --cached frontend/next-env.d.ts` and add it to `.gitignore`, as a separate, approved change.

### F. Sensitive or private data (never commit)

- `audit/**`: 814 files at classification time, about 145 MB. It contains:
  - **raw model output**: `audit/2026-11-04/mf06-groq-benchmark/runs/*/cases-*.jsonl`, `attempts.jsonl`, and `mf06-free-live/diagnostic-response.json`;
  - **provider quota and lease records**: `provider-quota-pause.json`, `quota-change-proposal.json`, `quota-change-authorization.json`, `quota-resume-check.log`, and `mf06-remediation/mock-lease-reconciliation.json`;
  - security attack evidence, including the forged token above;
  - database dumps and acceptance evidence (`2026-11-02/acceptance` 40 MB, `2026-11-03/mf05` 53 MB);
  - a `frozen-source/` copy of the backend from 16 November.

  None of it is needed to build or test the application, so it should stay local. The Stage 1 evidence (`audit/2026-11-17/stage1/`: rollback copies, build log, JUnit, screenshot) is in the same tree and follows the same rule.
- The local env files are already ignored.

### G. Uncertain ownership (needs a decision before committing)

| Path | Why it is uncertain | Recommendation |
|---|---|---|
| `docker-compose.yml` SonarQube service, `sonar-project.properties`, `run-sonar-scan.ps1` | Local static-analysis tooling, unrelated to product code. SonarQube runs with authentication disabled | Commit as its own `chore(tooling)` slice, or keep local. Do not mix it with product code |
| The prior audit reports (category D, second list) | Written by a previous agent session. Accurate as of this morning, but some statements are superseded (see `STAGE1_CRITICAL_BLOCKERS_REPORT.md`) | Commit as a `docs(audit)` slice together with the Stage 1 reports, or keep local |
| `backend/phase12_e2e/acceptance_storage.py` | Reads private identity files from `~/.codex/mediflow-acceptance-20261102/`, which are outside the repository and not committed | Commit the code. The identity files stay private |

## Proposed `.gitignore` additions (not applied)

```gitignore
# Local audit evidence: raw model output, quota records, dumps
audit/
# Generated reports
backend/pylint_report.txt
sonar-report.md
```

`next-env.d.ts` follows separately, as described in E.

## Proposed commit plan

Each slice was planned against the classification above and is ordered so that every intermediate commit still imports. `backend/tests/conftest.py` and `backend/alembic/env.py` carry only Stage 1 changes. `backend/app/orchestration/runtime.py` mixes earlier, unreviewed hunks with the two Stage 1 hunks (the `ensure_unprotected_database` import and call), so those two hunks are staged alone with `git add -p`. `frontend/package.json` and `package-lock.json` mix earlier changes (`lucide-react`, 16.3.4 → 16.4.3) with the 16.4.6 bump, so they stay whole in the frontend slice. Splitting a lockfile by hunk is not reliable.

| # | Commit | Contents |
|---|---|---|
| 1 | `chore(git): ignore local audit evidence and generated reports` | `.gitignore` (existing `backend/.runtime/` rule plus the additions above) |
| 2 | `fix(db): refuse schema-changing workflows on protected port 5543` (Stage 1 R1) | `backend/app/db/safety.py`, `backend/tests/test_database_safety.py`, `backend/tests/conftest.py`, `backend/alembic/env.py`, and only the two guard hunks of `backend/app/orchestration/runtime.py`. Verify with `python -m pytest --noconftest tests/test_database_safety.py` on the staged tree (`git stash --keep-index` is **not** to be used; check in a separate worktree instead) |
| 3 | `feat(backend): traffic controls, grounding, durable evaluation and MF remediation` | The rest of category A under `backend/`, including the remaining `runtime.py` hunks, plus `backend/pyproject.toml` and `backend/constraints-security.txt` |
| 4 | `test(backend): security, grounding, evaluation and guarded acceptance suites` | The rest of category C under `backend/`, plus `backend/data/evaluation/{baselines,datasets/mediflow_ai_eval/1.4.0,regression}` |
| 5 | `feat(frontend): role-aware shell, idempotent transport, Next.js 16.4.6` (includes Stage 1 R2) | Category A and C under `frontend/`, including the two deletions, `package.json`, `package-lock.json`, `next.config.mjs` and `next-env.d.ts` (or its removal, per E) |
| 6 | `chore(config): update environment templates` | The three `.env.example` files |
| 7 | `chore(tooling): local SonarQube service and scan script` | `docker-compose.yml`, `sonar-project.properties`, `run-sonar-scan.ps1`, if accepted (G) |
| 8 | `docs: MF and Phase 12 documentation, audit and Stage 1 reports` | Category D, with the prior audit reports if accepted (G) |

Verification before each commit: `git diff --cached --name-only` must list only the files in that slice, and the secret scan above must be re-run on the staged set. After commit 8: `git status --short` should list nothing, and `git status --ignored` should list only the ignored paths above. Then run `git log --stat -n 8` and compare the file count against this audit.

Expected end state, if the plan is approved: `git status` is clean except for ignored local artifacts, and HEAD contains the audited code, which satisfies the R3 target.

## Execution record (17 November, 12:19–12:40 IST)

| # | Commit | Files | Verification before committing |
|---|---|---:|---|
| 1 | `bc3ed75` chore(git): ignore local audit evidence and generated reports | 1 | `git check-ignore -v` confirms every intended path is ignored |
| 2 | `4d6a5f0` fix(db): refuse schema-changing workflows on protected port 5543 | 5 | Index exported with `git checkout-index` to a temporary folder. `pytest --noconftest tests/test_database_safety.py` there: **28 passed**, importing from the export |
| 3 | `afa8a4c` feat(backend): traffic controls, grounding, durable evaluation and MF remediation | 97 | Export: `import app.main, app.evaluation.cli, app.provision_admin, app.usage_controls` succeeds |
| 4 | `41c9e18` test(backend): security, grounding, evaluation and guarded acceptance suites | 100 | Export: the B4 selection gives **1,310 passed, 1 skipped, 1 failed**. B5 gives **14 passed**. The failure is `test_frontend_backend_policy_contract_is_identical`, which reads `frontend/lib/billing-policy.json` from slice 5 (25 of 25 pass at commit 5). The skip is a generated evaluation-run artifact in ignored `backend/data/evaluation/runs/` |
| 5 | `5335413` feat(frontend): role-aware shell, idempotent transport, Next.js 16.4.6 | 79 | Export, with `node_modules` linked: `tsc --noEmit` exits 0. Vitest **209 passed, 1 skipped** |
| 6 | `950b04f` chore(config): update environment templates | 3 | Diff reviewed: placeholders and defaults only. `TRAFFIC_KEY_SECRET` is empty |
| 7 | `e8714c1` chore(tooling): local SonarQube service and scan script | 3 | No token in the files. `SONAR_TOKEN` is read from the environment. See finding S1-10 |
| 8 | docs: MF and Phase 12 documentation, audit and Stage 1 reports | 39 | Markdown only. Before committing, `git status` showed nothing unstaged or untracked outside the slice |

Every commit's staged blobs were scanned with `audit/2026-11-17/stage1/scan_staged.py` (local, ignored), which reads the index rather than the working tree. It found **0 matches** for the real local secret values from `.env`, `backend/.env`, `backend/.env.test` and `frontend/.env.local` (values never printed). Pattern hits were all fake: the R1 test constant, three URLs whose password comes from a variable, and the literal `unused` in a guard-test URL that never connects.

Departures from the plan:

- **`.gitignore` also ignores the two rendered PDFs** (`/EXECUTIVE_SUMMARY.pdf`, `/STAGE1_EXECUTIVE_SUMMARY.pdf`). Category E excluded them from git, but the proposed additions did not ignore them, so the tree could never have been clean.
- **The two R1 hunks of `runtime.py` were staged without `git add -p`**, which is interactive. Instead, an index blob was built from the HEAD version plus exactly the import line and the guard call, then registered with `git update-index --cacheinfo`. The working-tree file was not touched. Commit 3 then staged the full file.
- **The staged trees were verified with `git checkout-index` exports**, not a second worktree. The effect is the same, and no branch or worktree metadata was created.
- **`frontend/next-env.d.ts` was committed in its current `.next/types` form.** It was later untracked in a separately approved ninth commit, together with the SonarQube `127.0.0.1` bind (S1-06 and S1-10).

## Status

R3 is complete. Every change is classified. Sensitive files, raw model output and quota records are excluded and ignored. The audited code is at HEAD in eight reviewable commits. After commit 8, `git status` lists nothing outside ignored paths. A ninth commit applies the two approved follow-up fixes. Pushing `master` was approved at 12:38.
