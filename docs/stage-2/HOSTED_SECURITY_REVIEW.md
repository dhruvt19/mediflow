# Hosted security review

Status: OPEN. The authenticated review reduced the observed SonarCloud security rating from E to C on draft PR 1; remaining installation-control findings still prevent A. It is not one of the two protected GitHub Actions contexts, but its failure remains visible and prevents a claim that all project security checks are green. No exclusions, quality-profile weakening or acceptance of unresolved vulnerability risk occurred. Six findings now have individual, evidence-backed false-positive decisions, described below. Earlier paragraphs retain historical observations.

## Implemented repairs

The hosted review led to real changes: CORS now wraps payload-limit responses; unused offline database password literals were removed; engineering output paths are bounded and existing evidence is preserved; scanner executables require their reviewed official binary hashes; dependency auditing uses the current Python interpreter; Docker image arguments are validated; model outputs require a new owned acceptance workspace; and Docker receipt names are revalidated immediately before inspection. Regression tests verify rejection before side effects.

## Findings requiring contextual review

An earlier detailed annotation review covered check 137004946161 for source `260e0c60d26439ba98bf77d90cfbdbe72f52a0bd`. The deliberately failing TypeScript probe on that head must be reverted. This analysis still reports CLI path/connection findings in `app/usage_controls.py`, a Docker argument finding in `ephemeral_storage.py`, evidence/provenance read-path findings in engineering scripts, and password protection for an intentionally unavailable offline URI.

- `usage_controls` is an explicit trusted local operator command, with no HTTP reconciliation endpoint. It requires an exact configured-store match and structured terminal-provider evidence. Evidence must be bounded JSON within the configured private store directory; a backup must be a new `.sqlite3` file in that directory. The backup uses exclusive creation, escaped `Path.as_uri()` locations and explicit read-only/read-write SQLite modes; both handles close before reconciliation. Regression fixtures exercise the boundary without releasing the three real uncertain leases. Do not make reconciliation automatic to silence analysis.
- Ephemeral Docker inspection now checks the exact run-bound container-name grammar immediately before invoking Docker and separates options from the target with `--`. A tampered-receipt regression verifies that Docker is never invoked for an option-like target. The hosted analyzer has not accepted this validation; no remote dismissal is claimed.
- Release artifact references are resolved and checked to stay within their evidence bundle before hashing. Release manifests, installed-wheel provenance and scan inputs now additionally require an existing bounded JSON file inside the owned engineering evidence roots. Dependency decisions must name the exact reviewed repository ledger. Tests reject unrelated paths, changed artifact bytes and escaping bundle references. These repairs still require hosted analysis; this document does not assert that every reported path issue is a false positive.
- Image runtime probes use inspected immutable SHA-256 image IDs, explicit option separators and `--pull=never`. The offline operator action rejects forwarded pytest/plugin arguments before execution. Both changes retain their original functionality and fail before effects on invalid input.
- The passwordless offline PostgreSQL URI points to loopback port 9 under provider-free test configuration. It names no live database and grants no access. Adding a fictitious embedded password would not secure a real service. Actual disposable acceptance databases use generated credentials and receipt-bound ownership.

Other annotations include build-install lifecycle review and maintainability debt. The immutable approved Stage 0 validator must not be rewritten or its manifest regenerated merely to silence style findings. Retain its original approved bytes.

## Evidence and limits

Actual check: https://github.com/dhruvt19/mediflow/runs/137004946161

Project analysis: https://sonarcloud.io/dashboard?id=dhruvt19_mediflow&pullRequest=1

The GitHub check and annotations are readable through the existing GitHub identity. The private SonarCloud issue API did not supply issue details without a SonarCloud session. No GitHub credential was sent to SonarCloud and no local Sonar credential was reused remotely. A SonarCloud-authorized reviewer must inspect the remaining issue flows and record remediation or justified issue-level decisions. The dependency approval for 370 image findings does not constitute acceptance of these separate source findings.

Full Stage 2 exit and production security approval remain blocked while required release evidence and this source-security review are unresolved. Provider-free testing may continue within its existing authorization; no merge or deployment is authorized.

The read-only Windows browser fallback ended at its URL-verification guard; no authenticated SonarCloud issue flow or issue-state modification was available through that attempt. CLI/GitHub verification continued independently.

Verified engineering head 49b0399b3ab8072189dfac1666d73f5b7d79b2be has a separate failed SonarCloud check 137094844276. Its failure is retained in the hosted completion summary; the seven passing mandatory GitHub Actions jobs do not override it.

Latest reviewed engineering head `494ff4b0e123e5d38814fe685604462cee96e535` passed all seven mandatory jobs in run `44992425668`. Its separate SonarCloud check `137116357006` remains failed with an E security rating. Current annotations include the bounded dependency-ledger read, receipt-validated Docker inspection and intentionally unavailable passwordless offline database URI; these require contextual issue-flow review. No analyzer failure was dismissed. The subsequent Windows browser attempt again stopped at its URL-verification guard. Direct unauthenticated project and quality-gate APIs returned 404 and issue search returned no accessible results, which is not evidence that issues are absent. The only configured Sonar credential found belongs to local SonarQube; it was not sent to SonarCloud.

## Authenticated issue-flow review

The owner subsequently authenticated SonarCloud. Its actual source/flow view at `f1dde08d49b6bb537a5900b80d3348f0e32c03a7` exposed 22 security findings, beyond the limited GitHub annotations. Six specific false-positive decisions were saved with their rationales; optional sharing of those review comments for analyzer improvement was disabled. This was an owner-authorized engineering review, not an invented independent human sign-off.

- `AaIAAkHDPPyy7kuXI2hk`: the displayed path flow follows the fixed `--scope` enum into JSON contents, not into the filename. Output separately requires canonical owned-root/suffix/no-overwrite checks. Traversal and preservation regressions pass.
- `AaIAAkFtPPyy7kuXI2gw`: immediately before Docker, the target must equal a fixed prefix/suffix around exactly 16 lowercase hexadecimal characters. Argument-list execution has no shell and uses `--`; tampered receipts are rejected before invocation. Immutable ownership checks remain afterward.
- `AaIAMotkPBfIgpF_EN-y`: the flagged passwordless URI is an unavailable loopback-port-9 offline target, not a provisioned PostgreSQL service. Actual acceptance databases use generated credentials and owned receipts. No fictitious hardcoded password was added to silence this finding.
- `AaIAAkHLPPyy7kuXI2hv`, `AaIAAkGkPPyy7kuXI2g8`, `AaIAAkGkPPyy7kuXI2hC`: these three bootstrap commands consume the checked-in bootstrap requirements, where all four distributions have exact `==` pins. The runtime copy uses the same file at `/tmp/constraints-bootstrap.txt`. The actual installed graph and image provenance also enforce the complete constrained versions. No floating-version exception was granted.

The remaining 16 installation-control findings are addressed by wheel-only Python dependency installation and disabled npm lifecycle scripts in the five reviewed CI/build definitions. Actual clean installs, frontend tests/builds and production-image checks must pass before these changes are certified. Local editable/first-party packaging still executes only the reviewed repository build backend with frozen bootstrap tools; `--only-binary=:all:` restricts third-party dependency resolution and is not represented as disabling first-party builds.

Evidence: `evidence/authenticated-sonar-review.json`, private rendered issue-flow/decision snapshots under `audit/stage-2/sonar-*-review.txt` and `sonar-*-decision.txt`, plus `sonar-reviewed-security-C.jpg`. A new hosted analysis is required to establish A; this review alone does not claim a green quality gate.

## Verified follow-up quality gate

At `bc830bf60d1c41fe95bdf2712691cc65688ff33a`, all seven ordinary CI jobs passed in run `45018947947`; SonarCloud check `137197581315` subsequently concluded success. The authenticated project UI showed **Quality gate: Passed** and security rating A. One relocated duplicate bootstrap-lock issue (`AaIDFQTdMDFofecqfwF_`) required the same exact-pin source-flow review after YAML folding changed its anchor. Its individual false-positive rationale was saved without optional analyzer-training sharing. The 16 genuine install restrictions passed actual clean builds. No profile/exclusion weakening was used. Private rendered evidence: `audit/stage-2/sonar-reviewed-security-A.jpg` and `.txt`. Prior failed analyses above are historical and retained.

## Merged source provenance and capacity limitation

PR source `e648a64ffdd1adec46ca37865178fdc51dbabaf9` passed SonarCloud check `137211546358`. Its Git tree `5ac63d9d7e9dfa780c80cd65dfe929ae7f870a1f` is exactly the tree at protected merge `1f6ad55991afc58ca77733babcc3a1a61755e0e6`, whose seven ordinary CI jobs passed in run `45049382508`. The separate master SonarCloud task `AaIETBAS9NjD9dXWe6N7` failed before analysis because 95,998 lines exceed the organization capacity of 50,000; GitHub check `137291309582` is cancelled. This capacity failure remains visible. No full-branch cloud PASS, billing upgrade, visibility change, source exclusion or quality-profile weakening is claimed. The repaired follow-up source requires its own PR review/checks.


## Supplemental source closeout

PR 2 SonarCloud check 137306688195 passed for `b381aa29a4c9c6a2572511a403e583ea47983c08`; its tree `2e2ac901b73581e6aafc495eec07a6fb5f91ccf6` equals selected merge `a385ec20a91f054db1dc8d4b8860f6049b2862dc`. All seven exact-merge jobs passed in 45056085182. Master cloud check 137311814792 is cancelled, not PASS; the earlier full-analysis capacity limit remains disclosed in the owner-approved supplemental plan. No full-branch analysis, billing upgrade, visibility change, exclusions or profile weakening is claimed. Actual five-gate collector 45057676902 and independent validator 45060090282 subsequently passed. See the final Stage 2 report for changed-source scan scope and remaining engineering-only risk.
