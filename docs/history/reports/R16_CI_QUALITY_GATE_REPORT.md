# R16 — mandatory CI quality gates

Date: 18 November 2026. Local quality validation: PASS. GitHub merge policy: PASS (applied and read back). Hosted workflow execution: NOT TESTED; workflow remains in the uncommitted working tree and has not been pushed.

## Implementation

`.github/workflows/ci.yml` defines `frontend quality` and `backend quality` for pull requests, master pushes and merge groups. Actions are pinned to verified commit SHAs. Permissions are read-only, fork pull requests receive no application secrets, jobs have timeouts and cancellation, and npm/pip caches are keyed to dependency manifests. Checks continue after an earlier quality failure unless cancelled, so lint/format/test failures stay visible. No `continue-on-error` is used.

Frontend uses Node 22, `npm ci`, `npm run type-check`, `npm run lint`, and `npm test -- --pool=threads --maxWorkers=2`. Backend uses Python 3.12, pinned CPU PyTorch, runtime/CI constraints, Ruff lint and formatting over backend plus operator scripts, and `python run_offline_tests.py`. It provisions no database and supplies no production credentials.

`backend/offline-tests.json` records the existing audited database-free selection plus database-safety, startup, auth and new Stage 4 unit tests. It is a deliberate suite boundary, not a selection inferred from whichever tests happen to pass. One database authorization test is explicitly deselected as in the prior audit and remains exercised by the guarded regression runner. Acceptance-guard tests run separately with their required plugin. Live RAG, database-backed application suites and guarded checkpoint tests are separate integration/acceptance layers; the offline suite is not a replacement for them.

The runner clears provider credentials, disables live generation/evaluation and model downloads, sets an unused explicit DB target on port 9, and never loads the schema-reset conftest. A real HTTP transport guard rejects nonlocal requests. Unexpected pytest skips fail CI. Only the explicitly named historical generated evaluation artifact is optional on a fresh checkout; its absence is displayed with `-ra`. No test source is disabled.

## Executed checks

- Node 22.19.0 / npm 10.8.3 / Python 3.12.2 / Ruff 0.5.7 locally.
- Frontend typecheck: exit 0. ESLint: exit 0. Vitest: exit 0, 209 passed, one explicit opt-in connected-transport skip. Logs in `audit/2026-11-18/stage4-current`.
- `ruff check . ../scripts --config pyproject.toml` and `ruff format --check . ../scripts --config pyproject.toml`, from backend: exit 0. Original two format failures were fixed without changing behavior.
- Audited offline runner initial pass: exit 0, 1357 passed, one declared database-only deselection; acceptance guards: 14 passed. After fixing the database-free startup-cleanup mock, the final manifest also includes its three cases and the explicit database-TLS regression. Final selection: 1361 passed plus 14 guards, exit 0; no unexpected skips.
- `python scripts/verify_quality_failures.py`: exit 0. Deliberate TypeScript error exited 2; ESLint violation, failing Vitest assertion, Ruff unused import, Ruff bad formatting and failing pytest assertion each exited 1. Temporary files were removed; tracked source was not deliberately broken. Evidence: `negative-gates.json` and six individual logs.
- A broad disposable-DB exploration failed (15 failed, 2567 passed). It is preserved, not relabelled as the offline selection. Missing evidence-directory/guarded-runner fixtures and an inappropriate shared-connection concurrency harness explain these failures; targeted reruns in the proper guarded runner passed. The startup cleanup unit was corrected to mock its independent pre-flight boundary and passed four unit cases with the new metrics test. No final full broad rerun is claimed.

## Merge enforcement

Initial GET: HTTP 404, branch unprotected. Applied `scripts/branch-protection.json` using:

```text
gh api --method PUT repos/dhruvt19/mediflow/branches/master/protection --input scripts/branch-protection.json
```

Exit 0. Response and read-back: contexts `frontend quality`, `backend quality`; `strict=true`; `enforce_admins=true`. Administrators are included; an up-to-date branch and both successful checks are required. Existing protection was absent, so no prior policy was replaced. See ignored `branch-protection.log`.

Linux copied-source dependency-resolution dry run on the rebuilt CPU image: exit 0. The selected platformdirs version was added to the CI constraints, and build setuptools is pinned. YAML jobs/triggers and all manifest paths were also validated. Explicit skip and outbound-transport negative cases passed.

Remaining: publish the reviewed workflow/code and observe both checks on an actual GitHub PR. Required check names are already configured; this report does not claim a hosted green run. Do not remove the required checks just to merge an unverified change.
