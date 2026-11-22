# Stage 2 environment reproducibility

Status: PASS for recorded local and exact-head hosted engineering reproduction; full release readiness remains separate.

## Preserved baseline

Original branch: `codex/stage-1-security-and-admission`. Original commit: `e9726a6b337feb24e740ef3539d5ceb8163c0637`. Working branch: `codex/stage-2-engineering-gates`. All 917 Git-visible input files, raw-byte SHA256 values, staged/unstaged binary patches, a repository bundle and the private configurations of 35 containers were preserved before edits. Original staged diff was empty. No reset or silent overwrite was used. Private preservation: `C:/Users/USER/.codex/private-baselines/mediflow-stage2-20261120T061200Z`. Publicly shareable baseline evidence is the sanitized manifest, not raw environments or dumps.

## Supported execution strategy

Canonical platform is Linux amd64. Backend: Python 3.12.16, CPU Torch 2.15.0+cpu. Frontend: Node 22.23.5 and build npm 10.9.9. Root `.python-version` and `.nvmrc`, immutable Docker base digests, runtime/dev/bootstrap constraints, npm lock integrity and actual pip installation reports define the process. Linux constraints are not advertised as a native Windows wheel recipe. Existing Windows Python 3.12.2, Torch 2.14.0 and Node 22.19.0 are diagnostic environments and are reported separately.

Python base: `python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b`. Node base: `node:22-bookworm-slim@sha256:e9f565d32859f0cbfb52125eafe8be39390f24dac302dc3cdf566e8ba3ab21ee`. Package indexes, OS security feeds and public advisory databases are network dependencies. This is a constrained, evidenced rebuild process, not a claim of a hermetic or byte-identical image across changing OS feeds.

## Executed evidence

- `docker build --no-cache --tag mediflow-api:stage2-clean backend`: PASS after engine recovery; initial engine-failed/cancelled attempt retained separately.
- Final backend build: PASS, including corrected base pip metadata and the libc security update.
- Frontend clean production Docker build: PASS. The final runtime uses the same Node binary in digest-pinned `gcr.io/distroless/cc-debian13:nonroot`, with no shell/npm/Python and a checksum-verified actual libc update. Builds and startup passed; current provenance/scan evidence records the final patched image.
- Clean quality-image installation: PASS with declared dev dependencies and `pip check`. Linux offline selection: 1,394 executed passes, one explicitly allowed historical artifact replay NOT_RUN, one deselected connected-only case; separate 14 guards pass. The first quality-image attempt failed because real Alembic/billing-policy resources were omitted; those actual resources were added and the failed attempt retained.
- Windows final offline selection: 1,395 passes, one deselection, 18 warnings; separate 14 safety guards pass. These are not represented as canonical Linux results.
- Canonical Linux frontend: Node 22.23.5/npm 10.9.9, strict types, lint and 209 tests passed with zero skips. Windows clean install/types/lint/build also passed. The PostgreSQL transport test executes separately and passed.

Raw command logs/exit records are retained under `audit/stage-2/`. `scripts/verify_engineering_images.py` verifies nonroot identities, source labels, exact runtimes, CPU-only Torch, installation reports, unique distribution metadata and dependency consistency in the built images. `phase12_e2e.image_startup` starts those images with only a new synthetic database and an internal network, no provider credential, no published host ports and no persistent application mounts. Its execution result must be recorded before claiming startup PASS.

The final patched-image startup now passed, including database/usage readiness, frontend login response and scoped cleanup. Curated evidence records this directly. The canonical Linux current offline suite also passed with 1,394 executed cases, one policy-visible historical NOT_RUN, one deselection and 14 separate guard passes. Actual Linux mypy reports success in the four-file strict boundary. The canonical Pylint command passes the exact 73-finding regression baseline.

## Runtime incident and source identity limits

The user explicitly approved the documented Docker recovery interruption, including 5543. No protected-schema migration, quota reconciliation or persistent resource deletion was performed. The configured 5545 application cluster and scoped search/vector services passed read-only post-recovery checks. Legacy `mediflow-postgres` has a checkpoint fault; source and forensic archive are retained, and a new unexposed recovery candidate was tested. See the recovery decision document. The initial baseline was healthy; root cause is not established.

The earlier local checks tested preserved working-tree content and did not certify the baseline commit as the revision of those edits. Actual exact-head hosted reproduction, image identities and run URLs are now retained below.

Curated evidence has a path-specific `-text` Git attribute, so its actual bytes and recorded hashes survive Windows/Linux checkouts. Ordinary source text keeps the repository's normal line-ending policy. These two integrity meanings are kept distinct.

Verified hosted closeout: https://github.com/dhruvt19/mediflow/actions/runs/44985356302, source `49b0399b3ab8072189dfac1666d73f5b7d79b2be`. All seven mandatory workflow jobs passed, including actual image scans and startup. Backend offline: 1402 executed passes plus one explicit optional historical NOT_RUN; frontend: 209 passes. Connected 28, separately labelled SDK plumbing 5, lifecycle 23, security 199 and transport 1 passed without skips. SonarCloud remains a separate failed source-security check; full Stage 2 exit is BLOCKED as explained in the final report. Historical failures above retain their actual outcomes.
