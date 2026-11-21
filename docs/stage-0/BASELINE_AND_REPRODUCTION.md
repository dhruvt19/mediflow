# Baseline and reproduction

**Current: S0-RC-4, full Stage 0 PASS under the user's explicit sole-owner final approval.** All seven tasks remain in scope. Prior separate-stakeholder pending language is historical and superseded for this personal project's Stage 0 governance; no independent professional approval is claimed. Production/patient-data use remain BLOCKED. See [approval and governance amendment](SOLE_OWNER_APPROVAL.md).


## Preserved source state

Original root `C:\Users\USER\Downloads\Mediflow`; branch `master`; HEAD `e9726a6b337feb24e740ef3539d5ceb8163c0637`. Exact UTC timestamp, complete porcelain inventory, 811 file SHA256/byte counts and tool/image versions: [manifest](baseline-manifest.json). There were 28 modified tracked files, no staged diff, and existing untracked Stage 4/independent-audit/roadmap files. The manifest is the authority for exact untracked paths/count. No tags or submodules were returned; only local master and origin/master were listed. Recent commits: e9726a6 Stage 3; ed21ce8 Stage 2; 33e0de1 tooling; 786d7d6 documentation; e8714c1 Sonar tooling; 950b04f configuration.

Private backup: `C:\Users\USER\.codex\private-baselines\mediflow-stage0-20261119-131518`. Windows ACL inheritance removed; only current Windows identity and SYSTEM granted full access. Administrators retain platform recovery powers; this is local access control, not encrypted offsite storage. Contains `history.bundle` (all refs), complete binary `unstaged.patch`, `staged.patch`, `status.txt`, byte-identical `snapshot/`, `manifest.json`, private `ignored-inventory.txt`, `acl.txt`, and independent raw audit backup plus `audit-integrity.json`. Never copy patches/private audit into ordinary tracked evidence without review. Bundle verification and every copied source/audit file hash were checked. Backup precedes branch creation.

Ignored material: 84,125 paths inventoried privately by name. Credentials/environment files, patient/runtime databases, caches, generated builds and installed dependency trees remain untouched and are intentionally not copied. The ignored PRGD is explicitly included in the source snapshot. Raw independent audit (3,028 files, 104,889,853 bytes) is separately copied under the restricted backup because it may include sensitive provider output. Source recovery is available; this is **not** database backup, secret escrow, or proof of full runtime restoration. Dependency/model artifacts must be provisioned independently; clean-machine execution is NOT_RUN.

Existing dirty work relates to Stage 4 container/CI/config/readiness/frontend/intake changes, supported by filenames and Stage 4 reports. Attribution to a particular previous agent/person is unverified. Root audit reports and independent reports overlap but differ; retain both. Existing .env.example/config, Docker/CI and intake/workflow changes can conflict with later work; do not auto-merge or reformat them. Exact source hashes establish the inspected state more precisely than HEAD alone. No pre-existing file is intentionally modified by Stage 0.

## Source recovery drill and runtime restoration instructions

A new clone of `history.bundle` was created under the restricted private backup in `source-recovery-drill/`, then all 811 snapshot files were restored there. HEAD, every source byte hash, complete binary unstaged diff and empty staged diff match the original. No dependencies, secrets or databases restored and no application started. Raw new-clone Git status additionally flags CRLF-restored files with empty normalized diffs; initial raw-status comparison failed, then direct complete binary-diff and byte-integrity comparison established source equivalence without changing original files. Result is retained privately and in [validation evidence](validation-results.json).

1. Verify backup ACL and bundle with `git bundle verify <private-backup>/history.bundle`; validate snapshot hashes against private/public manifests.
2. Clone the bundle into a **new empty destination**, checkout the original commit and original branch there. Never run recovery over this working tree.
3. Overlay `snapshot/` into that new clone. It includes tracked working bytes and all original untracked source/report files. Preserve staged/unstaged distinction using the saved index patch: this baseline had an empty staged patch. Review Git status against `status.txt`. The binary patches are an independent recovery path; do not both apply patches and overlay the same changes.
4. Obtain private configuration through its authorized custodian, regenerate disposable synthetic secrets, install dependencies and provision isolated model/index/database artifacts. Do not copy unknown patient stores. Do not restore to protected port 5543.
5. Compare all recovered source hashes and complete staged/unstaged binary diffs, execute approved isolated checks, and retain evidence. Source clone/overlay/hash/diff recovery has passed. Fresh install/start and runtime data restore remain NOT_RUN.

## Runtime prerequisites and commands

Observed tools: Python/system+venv 3.12.2; Node 22.19.0; npm 10.8.3; pip 26.2.1; Git 2.51.0.windows.1; Docker server 29.8.0; Compose 5.5.1. Backend declares Python >=3.11; CI/container use 3.12. Existing venv/node_modules availability is not clean-install evidence.

Frontend has `package-lock.json`; use `npm ci` in frontend. Backend `pyproject.toml` ranges plus `constraints-runtime-py312-linux.txt` and `constraints-ci.txt` are not a cross-platform universal lock. Container Dockerfiles pin Python/Node base digests; Compose PostgreSQL 16-alpine and Sonar community are mutable tags. Actual locally available image digests are in the manifest; their presence does not prove image/source correspondence or registry retention. No image was pulled or rebuilt here.

Full name-only configuration inventory: [environment-names.json](environment-names.json), derived from Settings and example files. Required secrets include DATABASE_URL, JWT_SECRET_KEY, TRAFFIC_KEY_SECRET and provider/search credentials when those integrations are enabled. Relevant nonsecret names include APP_ENV, BACKEND_API_URL, LLM_PROVIDER, LLM_BASE_URL, LLM_MODEL, QDRANT_URL, ELASTICSEARCH_URL, EMBEDDING_MODEL, RERANKER_MODEL, FILE_STORAGE_ROOT and MAX_REGENERATION_ATTEMPTS. Example-file values are not production policy. No real environment values are published.

Local dependencies: PostgreSQL 16 domain DB + separate LangGraph checkpoint state; Qdrant 1.19.1; Elasticsearch 8.19.3; local BGE and cross-encoder models; provider endpoint; local attachment and traffic-control SQLite persistence. Graph/domain transactions differ. No worker queue or independent agent deployment is present. [Operator runbook](../../OPERATOR_RUNBOOK.md) specifies existing owned disposable project/identity checks, ports 5565/5566/8086/9266/6366/3006 and no provider key. No infrastructure command was executed in Stage 0.

Documented developer commands, **not executed here unless listed in verification**:

- Backend dev startup from backend: `.venv\Scripts\python.exe -m uvicorn app.main:app --reload --no-proxy-headers`; frontend: `npm run dev`. Verify targets/identities and traffic-control store readiness first; startup may initialize checkpoint storage. The application owns its explicit trusted-proxy policy.
- Frontend build/start: `npm run build`, `npm run start`. Container builds: `docker build -t mediflow-api:stage4-verified backend`; corresponding frontend command in runbook.
- Migration: use only runbook `python scripts/stage4_ops.py migrate` after resource ownership/cluster identity validation. Entrypoint checks revision; it does not automatically migrate. Migration files remain unchanged. Never invoke Alembic against inherited environment/5543.
- Safe offline backend: `.\backend\.venv\Scripts\python.exe backend/run_offline_tests.py`. It replaces DB URLs with unused port 9, disables provider/model access, uses no conftest and installs external transport guards. Ordinary pytest may load protected configuration; do not use it.
- Frontend in frontend: `npm run type-check`; `npm run lint`; `npm test -- --pool=threads --maxWorkers=2`.
- Canonical CI Ruff **from backend**: `.venv\Scripts\python.exe -m ruff check . ../scripts --config pyproject.toml` and `format --check` with same paths/config. Root-relative invocation has different exclusion/import-root behavior; its failure is recorded separately.
- Connected/regression/security/lifecycle suites require the explicit identity-guarded `phase12_e2e.run --isolated-acceptance` harness. They are not authorized by an arbitrary DB URL and were not rerun here.

CI: existing untracked `.github/workflows/ci.yml` has frontend/backend jobs, pinned actions, read-only contents and offline tests. Historical audit reports absent hosted matching quality run. Stage 0 does not publish it, query remote policy, or validate a hosted run. Reproduction gaps and production decisions remain explicit.

## S0-RC-2 provenance and additional recovery verification

Before revision, all 19 existing Stage 0 files and their hashes/status were preserved privately under the original restricted baseline's `contract-revisions/20261119T081003Z` directory. Public name/hash-only provenance is retained in `audit/2026-11-19-stage0-closeout/preserved-contract.json` (local ignored evidence). Original RC1 reports remain there, including their actual test scope and failed attempts; they are historical rather than rerun results.

The additional source check compared all 811 original working files, all 811 private snapshot files and all 811 recovered-copy files: 2,433 hashes, zero mismatches. The Git bundle was verified again. This is source recovery, not database restore, secret escrow or a new clean-machine runtime test. Current commands/results and retained evidence are in [validation results](validation-results.json) and [verification report](../../STAGE_0_VERIFICATION_REPORT.md). Source/application behavior, PRGD, dependencies and running services are unchanged.
