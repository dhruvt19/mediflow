# Stage 2 reproduction commands

Canonical platform: Linux amd64 containers/hosted Ubuntu 24.04. Backend Python 3.12.16, CPU Torch 2.15.0+cpu; frontend Node 22.23.5 and build npm 10.9.9. Existing native Windows installations are useful diagnostics but do not replace the clean Linux result. Linux-specific Python constraints are not a Windows installation recipe. Do not use any ignored developer environment as a CI identity.

## Build and inspect actual images

From the repository root, build images sequentially:

```text
docker build --tag mediflow-api:stage2-review backend
docker build --tag mediflow-frontend:stage2-review frontend
docker build --build-arg RUNTIME_IMAGE=mediflow-api:stage2-review -f backend/Dockerfile.quality --build-context engineering=./scripts --build-context frontend=./frontend --tag mediflow-quality:stage2-review backend
```

The frontend retains the exact Node binary from its pinned official build image in a pinned distroless Debian 13 C++ runtime. It has no interactive shell, npm or Python. Its healthcheck uses the explicit Node executable. A checksum-locked Debian libc security package updates actual library files and matching package inventory; the package lock, verified replacement-file coverage and `/app/provenance/runtime-os.json` document the assembly. The backend installs the same reviewed libc release through APT. Do not edit package inventories to hide findings or remove embedded SBOMs.

Use a source commit label for committed builds. Local dirty-tree builds must also record that state and source-content hashes; a label equal to the old baseline commit is not evidence that edits belong to that commit. The hosted workflow supplies its exact checked-out head SHA.

## Provider-free ordinary tests

From backend, use `python run_offline_tests.py`. The runner replaces inherited database/provider settings, disables external-provider calls, executes its explicit manifest and separately executes safety guards. Do not run plain pytest with a developer `.env.test`; it may point at a protected database and will be refused. A clean checkout's single optional historical raw-provider replay is NOT_RUN when its generated artifact is absent, with its exact policy visible in `offline-tests.json`; unexpected skips fail.

From frontend on the pinned Node version: `npm ci`, `npx --no-install next typegen`, `npm run type-check`, `npm run lint`, `npm test -- --pool=threads --maxWorkers=2`, then `npm run build`. The 209-test unit selection excludes the separately required actual PostgreSQL transport test by configuration. Empty selections fail. The connected configuration refuses use outside the guarded transport runner.

## Fresh acceptance

From backend in a declared installed environment with Docker available:

```text
python -m phase12_e2e.ephemeral_environment --suite connected --evidence-dir ../reports/ci/connected
python -m phase12_e2e.ephemeral_environment --suite lifecycle --evidence-dir ../reports/ci/lifecycle
python -m phase12_e2e.ephemeral_environment --suite security --evidence-dir ../reports/ci/security
python -m phase12_e2e.ephemeral_environment --suite transport --evidence-dir ../reports/ci/transport
python -m phase12_e2e.image_startup --backend mediflow-api:stage2-review --frontend mediflow-frontend:stage2-review --evidence-dir ../reports/ci/startup
```

Every run owns new labelled resources and a private receipt; it checks identity before setup/cleanup. PostgreSQL/search/vector data uses tmpfs, generated test credentials and high loopback ports. Startup uses a new internal network, no provider credential and no published API/UI ports. Required service image digests and public model file revisions/hashes are in source. Pull the exact images listed by CI before first use. Model downloads are anonymous and do not use a developer token/cache. Original 5543/5545 storage, original corpus and existing provider quota reservations are outside this test setup.

Validate each JUnit file with `python scripts/engineering_gates.py junit PATH` from root. For the offline file only, add `--optional-archives backend/offline-tests.json`. Run `python scripts/verify_engineering_failures.py --evidence-dir reports/ci/negative` for real failure probes. Their expected nonzero child exits are required evidence; the runner itself fails if a gate does not reject its probe.

## Security and release boundary

Install locked public tools with `python scripts/install_locked_tools.py --destination OWNED_DIRECTORY`. Choose a fresh empty directory; existing files are retained. Archives and the scanner executable are checksum verified before execution, so `--trivy` cannot substitute an arbitrary program. Audit tooling uses its own active Python interpreter, not a caller-selected executable. Engineering JSON outputs are confined to generated `reports/ci`, local `audit/stage-2`, or the quality image's declared `/evidence` mount; choose new filenames instead of overwriting evidence. Scan actual built images using Trivy, all severities, with no `ignore-unfixed`; run the exact advisory decision gate afterward. Source scanning reads the exact commit tree and publishes redacted findings. A clean application npm/pip audit is not a clean runtime-image scan.

Publication and branch-policy changes require the specific authorization in the Stage 2 prompt. Credentialed release evaluation has a separate documented account/budget/environment boundary and remains blocked when its actual evidence is unavailable. Do not initialize another quota store around the existing developer provider key, clear uncertain reservations, deploy, or claim clinical readiness as a way to finish engineering verification.

Plain pytest now refuses its legacy create/drop lifecycle unless an owned ephemeral receipt, effective connection target and live cluster identity are verified. An absent TEST_DATABASE_URL falls back only to unavailable loopback port 9. Setting a shared database URL alone is insufficient authorization. Use the documented offline runner or fresh-resource provisioner; imported legacy data fixtures do not register the destructive lifecycle.

## Cross-platform signed inputs

Signing binds exact committed evaluation JSON bytes. The first hosted admission correctly rejected CRLF working-tree fingerprints against the Linux LF checkout before any provider access. Original local bytes are privately preserved; targeted `.gitattributes` now enforce LF for versioned evaluation JSON and the supplemental plan. Verify `git ls-files --eol backend/data/evaluation/config/default.json backend/data/evaluation/datasets/mediflow_ai_eval/1.4.0/dataset.json` shows index/worktree LF and a clean Git diff before signing. Do not recompute approved Stage 0 manifests or waive fingerprint checks.
