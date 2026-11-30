# AUD-036: container image dependency remediation

Date: 2026-11-27. Scope: the release images built from `backend/Dockerfile` and `frontend/Dockerfile`.

**Result: the acceptance criterion is not "0 HIGH". It is met through justification.** After remediation the
two release images carry 52 HIGH and 0 CRITICAL instances. Every one of them has no fixed package
published upstream, and the vulnerable code is not reachable in these images. Each is justified below
with a review date of 2026-12-15 and an expiry of 2026-12-22. Every finding that has a fix was
remediated, with one exception: a record inside pip's vendored-component SBOM, which no released pip
fixes (see H8).

The risk acceptance ledger was narrowed and now **fails closed until the owner reconfirms it** (see "Ledger").

## What changed

| File | Change |
|---|---|
| `backend/Dockerfile` | Both stages use the current `python:3.12-slim@sha256:191083cd…` (Debian 13.8, Python 3.12.16, OpenSSL 3.5.9; the old digest was Debian 13.7, OpenSSL 3.5.7). Removed `gcc libpq-dev` from the build stage, which never compiled anything because every install is `--only-binary=:all:`. Runtime: removed Debian `libpq5`. psycopg runs its `binary` implementation with its own bundled libpq (verified: `psycopg.pq.__impl__ == "binary"`, libpq 170006), so no code loads `libpq5`, and dropping it removes the Debian Kerberos/LDAP/SASL tree (56 HIGH instances in the ledger's reference image). The published Debian security updates that were missing from the base are pinned: `libzstd1 1.5.7+dfsg-1+deb13u1` (CVE-2026-124851) and `passwd`/`login.defs 1:4.17.4-2+deb13u1`. The `libc6 2.41-12+deb13u5` pin stays, because the verifier checks it. `apt list --upgradable` reported nothing left after this. Purged the unused `mount` package and cleared every setuid/setgid bit; 0 such files remain. The base image's pip 25.0.1 is uninstalled instead of being overwritten by a second pip install. The runtime copies only `/usr/local/bin` and `site-packages` from the build stage, not a second copy of the interpreter and standard library. |
| `frontend/Dockerfile` | Bumped all three base digests: `node:22-bookworm-slim@sha256:be979e55…` (the Node v22.23.5 binary is byte-identical, sha256 `2f822d54…`), `gcr.io/distroless/cc-debian13:nonroot@sha256:29ee7076…` (OpenSSL 3.5.9, `libzstd1 …+deb13u1`, and libc6 already at the locked `2.41-12+deb13u5`), and `python:3.12-slim@sha256:191083cd…` for the runtime-patch stage. `runtime_os_patch.py` and `runtime-os-lock.json` are unchanged and still verified. Their layer is now 4.1 kB because the base already ships the locked libc6. |
| `docs/stage-2/DEPENDENCY_RISK_ACCEPTANCE.json` | Narrowed to the owner-approved entries that are still present (see "Ledger"). |
| `reports/ci/aud036/*` | New scan evidence. Nothing existing was deleted. |

These files are unchanged, and the build still verifies them: `backend/constraints-*.txt`, `backend/pyproject.toml`,
`backend/third-party-artifacts.json`, `frontend/package.json`, `frontend/package-lock.json`, `frontend/runtime-os-lock.json`, `backend/Dockerfile.quality`, `docker-compose.yml`
and `compose.stage4.yml`. The torch wheel installed in the new image has sha256 `0955c7e3…be3`, which equals
`third-party-artifacts.json`, so no manifest needed regeneration. No Python or npm dependency version changed: neither
scanner reported a Python or npm advisory that has a fix, apart from H8. Nothing under `backend/app`, `backend/tests`,
`backend/alembic`, `frontend/app`, `frontend/components`, `frontend/lib` or `frontend/tests` was modified.

## Before and after

All scans used Trivy 0.76.2 (`aquasec/trivy:0.76.2`, the version in `scripts/tool-lock.json`) and one frozen DB
(v2, UpdatedAt 2026-11-27 13:04:37 UTC). Each scan ran with `--skip-db-update`, `--image-src docker --parallel 1 --scanners vuln`,
the same flags as CI. Counts cover all severities, without `--ignore-unfixed`. "Fixable" is the subset that has a published fix,
which is what `--ignore-unfixed` would leave.

| Image | ID | Size (bytes) | All findings | HIGH | CRITICAL | HIGH with a fix |
|---|---|---:|---:|---:|---:|---:|
| Ledger reference backend `mediflow-api:stage2-current` | `2f40dcec2c4d` | 2,403,418,353 | 329 | 111 | 0 | 58 |
| Backend, current Dockerfile rebuilt today `mediflow-backend:aud036-before` | `269161264eca` | 2,405,042,645 | 257 | 55 | 0 | 2 |
| **Backend, remediated `mediflow-backend:aud036`** | `de62e08462c4` | **2,344,178,159** | **219** | **50** | **0** | **1 (H8)** |
| Ledger reference frontend `mediflow-frontend:stage2-current` | `7ac42f6b2f57` | 333,745,726 | 57 | 3 | 0 | 1 |
| Frontend, current Dockerfile rebuilt today `mediflow-frontend:aud036-before` | `5ec4daf4a529` | 338,806,908 | 57 | 3 | 0 | 1 |
| **Frontend, remediated `mediflow-frontend:aud036`** | `b2706add5913` | **319,999,076** | **56** | **2** | **0** | **0** |

Notes on these numbers:

- The audit's figure, 108 HIGH, came from the 2026-11-22 DB. On today's DB the same reference images show 114 HIGH (111 + 3), because new advisories were published since.
- Today's rebuild of the unchanged backend Dockerfile is already down to 55 HIGH. The unpinned `apt-get install libpq5` now pulls the fixed `krb5 1.21.3-5+deb13u2`. The remediation removes that package tree altogether.
- Size: the backend is 60.9 MB smaller (−2.5%) and the frontend 18.8 MB smaller (−5.6%). The backend size is dominated by the torch CPU wheel (809 MB of 1.6 GB `site-packages`). See R3.
- Even before this change, the current ledger already failed the CI gate (`scripts/security_gates.py`) against both reference images and both rebuilds. Today's DB has new advisory identities: 60 HIGH unapproved on the reference backend, 2 HIGH on the frontend.
- Complementary checks: `pip-audit 2.10.1` found 0 known vulnerabilities across all 116 runtime distributions (torch audited as public 2.15.0; transformers 5.23.0, sentence-transformers 6.3.0) (`reports/ci/aud036/backend-after-pip-audit.json`). `npm audit --package-lock-only` on the frontend lockfile reported 0 vulnerabilities, both production-only and all dependencies; it ran in a throwaway container, with no host install.

## Remaining HIGH/CRITICAL, with justification

Review by **2026-12-15**. Expiry **2026-12-22**, the same as the existing engineering-only acceptance and not extended. Re-review is
also required earlier on any Debian DSA/DLA or point release for these packages, a new pip release, a changed severity, or any
change in exposure. No CRITICAL findings remain. None of these is approved for production, clinical use or internet exposure.

### Backend `mediflow-backend:aud036`: 50 instances

| # | Advisory | Packages (instances) | Fix upstream? | Why it is not reachable here |
|---|---|---|---|---|
| H1 | CVE-2026-76642, CVE-2026-78408, CVE-2026-78409, CVE-2026-78410 (util-linux 2.41.5-0+deb13u1) | util-linux, bsdutils, libblkid1, libmount1, libsmartcols1, libuuid1, liblastlog2-2, login (8 × 4 = 32) | No. Debian 13 status `affected`; 2.41.5-0+deb13u1 is the newest trixie build. | Three are flaws in mount(8) helper/hook logic that a SUID `mount` exploits. The `mount` package is purged and the image has 0 setuid/setgid files. The fourth needs root running `nsenter --join-cgroup`. The service runs as uid 10001, never runs mount or nsenter, and has no capability to mount. The remaining packages are Essential or required dependencies of `util-linux`; they are flagged because they share the source package. |
| H2 | CVE-2025-69720 (ncurses 6.5+20250216-2) | libncursesw6, libtinfo6, ncurses-base, ncurses-bin (4) | No. Debian 13 `affected`. | A stack overflow in the `infocmp` command-line tool (`progs/infocmp.c`), not in the libraries. Nothing in the service runs `infocmp`. |
| H3 | CVE-2026-119373, CVE-2026-119374, CVE-2026-119379 (sqlite 3.46.1-7+deb13u2) | libsqlite3-0 (3) | No. Fixed in upstream 3.54.0; not backported to Debian 13. | These need FTS5 tables (detail=none, or a corrupted FTS5 index with secure-delete), or an applied session-extension changeset. The app uses `sqlite3` only for its own traffic-control store (`app/core/traffic.py`, `app/usage_controls.py`), an app-owned file under `/var/lib/mediflow`. It uses a fixed schema and app-written SQL; it has no FTS, no changesets and no extension loading (checked with grep), and CPython 3.12 exposes no session API. An attacker would need write access to that file or arbitrary SQL execution. |
| H4 | CVE-2026-107494, CVE-2026-124709 (OpenSSL 3.5.9-1~deb13u1) | libssl3t64, openssl, openssl-provider-legacy (6) | No. Debian status `fix_deferred`; 3.5.9 is the newest trixie build. | Both are in OpenSSL's QUIC stack. CPython's `ssl` module has no QUIC API, and the API, uvicorn and outbound clients use TLS over TCP. These 6 are new identities (version 3.5.9) that the owner has not yet approved. |
| H5 | CVE-2026-16742 (systemd 257.13-1~deb13u1) | libsystemd0, libudev1 (2) | No. Debian 13 `affected`. | This is a systemd-homed privilege escalation. The container has no systemd, no homed and no logged-in users; only the client libraries are present. |
| H6 | CVE-2026-54369 (acl 2.3.2-2+b1) | libacl1 (1) | No. Fixed in upstream acl 2.4.0; Debian 13 `affected`. | It needs a privileged process to call libacl path functions on attacker-controlled paths. No privileged process runs: uid 10001 and no setuid binaries. |
| H7 | CVE-2026-9538 (perl 5.40.1-6+deb13u1) | perl-base (1) | No. Debian `fix_deferred`. | The flaw is in Archive::Tar, which `perl-base` does not ship (`dpkg -L perl-base` lists 0 Archive files). It is flagged by source package. |
| H8 | CVE-2025-47273 (setuptools 70.3.0) | setuptools, from `pip/_vendor/bom.cdx.json` (1) | Fixed in setuptools 78.1.1, but pip 26.3 is the newest pip on PyPI (checked 2026-11-27) and still vendors setuptools 70.3.0. | pip vendors only `pkg_resources/__init__.py`, which was verified in the image. The vulnerable `setuptools.package_index.PackageIndex` code is absent. The service never runs pip. The real runtime setuptools is 84.2.1. Removing pip would break `Dockerfile.quality` and the `pip check` in the verifier. |

### Frontend `mediflow-frontend:aud036`: 2 instances

| # | Advisory | Package | Fix upstream? | Why it is not reachable here |
|---|---|---|---|---|
| F1 | CVE-2026-107494, CVE-2026-124709 | libssl3t64 3.5.9-1~deb13u1 (2) | No. Debian `fix_deferred`. | No process loads the Debian libssl. The Node binary links only libdl, libstdc++, libm, libgcc_s, libpthread and libc (checked with `ldd`; it bundles OpenSSL 3.5.9 statically). The only ELF files in the image that reference `libssl.so.3` are OpenSSL's own engine modules. The Next.js server is HTTP over TCP. These are new identities that the owner has not yet approved. |

## Ledger (`docs/stage-2/DEPENDENCY_RISK_ACCEPTANCE.json`)

- Removed 168 entries that the remediated images no longer contain, 64 of them HIGH. The 202 owner-approved entries whose exact identity is still present are kept unchanged: backend 161 (44 HIGH), frontend 41 (0 HIGH). No entry was added and no rationale was edited.
- `summary` and `reference_artifacts` now describe the kept entries and the new images and scans. `status` is now `PENDING_OWNER_RECONFIRMATION`. An `aud036_revision` block records the change.
- The owner's `approval` receipt from 2026-11-21 is kept verbatim. Its `exceptions_sha256` binds the original 370-entry list, so `security_gates.py` now **fails closed** for both profiles. That is intentional: only the owner can approve. I checked with the project's own gate: FAIL, 219/219 and 56/56 unapproved. In an in-memory simulation, the proposal below would pass for engineering scope and still fail for production.
- Residual findings the owner has not yet approved: 73 (8 HIGH: H4 and F1; the rest MEDIUM, LOW and UNKNOWN, all with no vendor fix). The complete proposed list (275 entries) is in `reports/ci/aud036/proposed-exceptions-aud036.json`, with its digest `exceptions_sha256`. Approving it means writing the owner's actual response with that digest into the ledger.

## Residual items not done

- **R1: libraries bundled in psycopg-binary are invisible to Trivy.** `psycopg-binary 3.2.13`, the newest release allowed by `pyproject.toml` (`psycopg[binary]>=3.2,<3.3`), bundles its own OpenSSL 3.5.4 (Sep 2025), libpq 17.6, MIT krb5, OpenLDAP and Cyrus SASL 2.1.28 in `psycopg_binary.libs`. This copy, not Debian's, is what psycopg loads, both before and after this change. `psycopg-binary 3.3.9` bundles OpenSSL 3.5.9 and libpq 18. Moving to it needs a change to the dependency range in `pyproject.toml`, a constraints regeneration, and connected PostgreSQL regression testing of `psycopg-pool 3.2.8` and `langgraph-checkpoint-postgres 3.1.3`. It was not done in this scope. The alternative is to use the system libpq (a Debian package, so apt patches apply) via psycopg's `c` or `python` implementation; that is also a dependency change.
- **R2: owner reconfirmation of the narrowed ledger and the proposal.** Until then the image gate stays red.
- **R3: further shrinking.** torch ships 109 MB of C++ test binaries (`torch/test`) and 63 MB of headers. Pruning them would alter the contents of the verified wheel, so it was not done. A substantial reduction would mean replacing torch and sentence-transformers inference, for example with ONNX Runtime, which is a code change.
- **R4:** the frontend's libc runtime-patch stage is now a no-op and could be retired together with the libc check in `scripts/verify_engineering_images.py`. The unused Debian `libssl3t64` (F1) could be removed by assembling the runtime without it. Both were left alone to keep the verified structure intact.
- **R5:** the pinned apt versions will fail the build once Debian supersedes them, as the existing libc6 pin already does. That is the intended prompt to refresh the pins with `apt list --upgradable`.

## Verification performed (actual results)

- `python scripts/verify_engineering_images.py --backend mediflow-backend:aud036 --frontend mediflow-frontend:aud036 --head 616edc40… --output reports/ci/aud036/image-provenance-after.json` returned **PASS**. It confirmed Python 3.12.16, torch 2.15.0+cpu with no CUDA, 4 install reports, no duplicate distributions, `pip check`, nonroot users `mediflow` and `65532:65532`, Node v22.23.5, a frontend libc patch matching the lock, and backend libc6 at 2.41-12+deb13u5. The images carry the label `source-state=working-tree`, not a committed revision.
- `docker run --rm --network none mediflow-backend:aud036 python -c "import app.main; print('ok')"` exits 1, and so does the before image. The entrypoint deliberately rejects `APP_ENV=production` without a JWT signing secret. With `-e APP_ENV=test` and no secrets it prints `ok`, exit 0, on both before and after images.
- Offline suite: the runtime image has no test entrypoint; it lives in `Dockerfile.quality`. `mediflow-quality:aud036` was built on the remediated runtime, and `docker run --rm --network none mediflow-quality:aud036` ran 1823 passed, 7 failed and 1 skipped, plus a guard suite of 14 passed. The failures are in `tests/security_adversarial/*grounding*`, which another engineer was editing at the time. Rebuilding on before and after runtimes from the same tree produced identical results, so they are not caused by this change (`reports/ci/aud036/verification-aud036.txt`).
- Frontend: `next build` ran inside the image build. The first attempt failed on TypeScript errors in files that were mid-edit in `frontend/components` and `frontend/lib`; the retry succeeded with the same lockfile. Run on `127.0.0.1:39436`, `GET /login` returned HTTP 200 with CSP and `X-Frame-Options` headers, and the container became `healthy` before it was stopped. The after image was built about 13 minutes after the before image, so the application source differs slightly between them; dependencies do not.

## Reproduce

```bash
# Scanner and frozen DB
docker pull aquasec/trivy:0.76.2
docker volume create aud036-trivy-cache
MSYS_NO_PATHCONV=1 docker run --rm -v aud036-trivy-cache:/root/.cache/trivy aquasec/trivy:0.76.2 image --download-db-only

# Baseline (the previous Dockerfiles, unchanged at git HEAD, over the same build context) and remediated builds
git show HEAD:backend/Dockerfile  | docker build -f - -t mediflow-backend:aud036-before  backend
git show HEAD:frontend/Dockerfile | docker build -f - -t mediflow-frontend:aud036-before frontend
# (the verifier requires the revision label; it was added to the aud036 tags with a LABEL-only rebuild)
L="--label org.opencontainers.image.revision=$(git rev-parse HEAD) --label com.mediflow.source-state=working-tree"
docker build $L -t mediflow-backend:aud036  backend
docker build $L -t mediflow-frontend:aud036 frontend

# Scan (repeat per image/name); OUT is reports/ci/aud036 as an absolute Windows path
T="docker run --rm -v /var/run/docker.sock:/var/run/docker.sock -v aud036-trivy-cache:/root/.cache/trivy -v $OUT:/out aquasec/trivy:0.76.2"
F="--quiet --skip-db-update --image-src docker --parallel 1 --scanners vuln"
MSYS_NO_PATHCONV=1 $T image $F --format json --output /out/backend-after-all.json mediflow-backend:aud036
MSYS_NO_PATHCONV=1 $T image $F --severity HIGH,CRITICAL --format json --output /out/backend-after-high-critical.json mediflow-backend:aud036
MSYS_NO_PATHCONV=1 $T convert --quiet --format table --output /out/backend-after-high-critical.txt /out/backend-after-high-critical.json
MSYS_NO_PATHCONV=1 $T image $F --severity HIGH,CRITICAL --ignore-unfixed --format json --output /out/backend-after-high-critical-fixable.json mediflow-backend:aud036
MSYS_NO_PATHCONV=1 $T convert --quiet --format table --output /out/backend-after-high-critical-fixable.txt /out/backend-after-high-critical-fixable.json

# Gate and runtime checks
python scripts/security_gates.py --report reports/ci/aud036/backend-after-all.json --decisions docs/stage-2/DEPENDENCY_RISK_ACCEPTANCE.json --profile backend --scope engineering --output reports/ci/aud036/<new>.json
python scripts/verify_engineering_images.py --backend mediflow-backend:aud036 --frontend mediflow-frontend:aud036 --head "$(git rev-parse HEAD)" --output reports/ci/aud036/<new>.json
docker run --rm --network none -e APP_ENV=test mediflow-backend:aud036 python -c "import app.main; print('ok')"
docker run -d --rm --name aud036-frontend-smoke -p 127.0.0.1:39436:3000 mediflow-frontend:aud036 && curl -i http://127.0.0.1:39436/login; docker stop aud036-frontend-smoke
docker run --rm python:3.12-slim@sha256:191083cdf6c7bda8c76158983163ead5d5cf7b77cf3033e805bb0f5296f51b4b sh -c 'apt-get update -qq && apt list --upgradable'
```

Evidence in `reports/ci/aud036/`:

- `{reference-backend-stage2-current,reference-frontend-stage2-current}-all.json`
- `{backend,frontend}-{before,after}-{all,high-critical,high-critical-fixable}.json` and the matching `.txt` tables
- `image-provenance-after.json`, `backend-after-pip-audit.json`, `proposed-exceptions-aud036.json` and `verification-aud036.txt`

## Follow-up, 28 November 2026: psycopg 3.3 (approved by the owner)

`psycopg[binary]` moved from 3.2.13 to **3.3.9** (`pyproject.toml` range `>=3.3.9,<3.4`;
`constraints-runtime-py312-linux.txt` pins `psycopg` and `psycopg-binary` 3.3.9;
`psycopg-pool` 3.2.8 and `langgraph-checkpoint-postgres` are unchanged and compatible).
The image was rebuilt as `mediflow-backend:aud036-psycopg33`.

| Check | Result |
|---|---|
| Libraries bundled inside `psycopg_binary.libs` (read from the image) | OpenSSL **3.5.4 → 3.5.9**, libpq **17.6 → 18.6** |
| Trivy 0.76.2, same frozen DB and flags (`reports/ci/aud036/backend-psycopg33-high-critical.json`) | 50 HIGH, 0 CRITICAL - unchanged, because Trivy does not see wheel-bundled shared libraries (the reason this upgrade was the remaining open item) |
| `scripts/verify_engineering_images.py` (`reports/ci/aud036/image-verification-psycopg33.json`) | PASS |
| Backend offline suite on 3.3.9 | 2,038 passed, 0 failed |
| Backend database suite on 3.3.9 (throwaway PostgreSQL) | 1,467 passed, 6 skipped; the 2 remaining failures are the known connected-harness test (runs in the security suite) and the documented traffic-replay harness flake |

The risk ledger is unchanged and still **`PENDING_OWNER_RECONFIRMATION`**: the residual list
(`reports/ci/aud036/proposed-exceptions-aud036.json`) needs the owner's review before the image
gate can pass.

## Owner reconfirmation, 30 November 2026

The owner approved the ledger in chat. Question asked: "Do you approve the engineering-only risk
acceptance for these 279 findings?" Response, recorded verbatim in `approval.actual_response`:
"Yes, approve it".

- `docs/stage-2/DEPENDENCY_RISK_ACCEPTANCE.json` is now `ACCEPTED_ENGINEERING_ONLY` with 279 entries:
  the 275 proposed entries above (proposal digest `168edcdc…`, verified unchanged) plus 4 found by the
  CI image scan of 30 November, all one advisory: CVE-2026-137898, LOW, in Debian `libpam-modules`,
  `libpam-modules-bin`, `libpam-runtime` and `libpam0g` 1.7.0-5, with no fixed version published. They
  carry the same rationale as the other vendor-unfixed OS entries. No rationale was edited.
- Totals: backend 223 (50 HIGH, 79 MEDIUM, 81 LOW, 13 UNKNOWN), frontend 56 (2 HIGH, 35 MEDIUM,
  17 LOW, 2 UNKNOWN); 52 HIGH, 0 CRITICAL. The only advertised fixes are the 3 setuptools 70.3.0
  records in pip's vendored SBOM (H8).
- Scope and dates are unchanged: engineering only, review by 2026-12-15, expiry 2026-12-22. Production,
  clinical use and internet exposure are not authorized. The 2026-11-21 receipt is kept verbatim as
  `superseded_approval_2026_11_21`.
- `scripts/security_gates.py` with the new ledger and the CI scans of commit `f8e91e8`: PASS for both
  profiles, 223/223 and 56/56 accepted.
