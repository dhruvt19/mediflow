# Stage 2 publication and branch-policy plan

Status: PREPARED, NOT AUTHORIZED. No repository push, PR creation, merge, deployment, visibility change or branch-policy mutation has occurred during Stage 2.

## Concrete scope

Publish only the reviewed `codex/stage-2-engineering-gates` branch to the existing private `dhruvt19/mediflow` repository and open a draft PR against master. Its history retains the separately committed 917-file Stage 0/1 input checkpoint followed by the scoped Stage 2 changes. The exact local candidate commit, file-change manifest and patch hash are recorded in the accompanying local publication manifest after preparation. Preserve all separate `docs/project-report` work locally and exclude it from these commits. Never upload ignored real environments, private container configurations, database dumps, forensic archives, model caches or access-bearing receipts.

Use an isolated owned checkout for hosted verification repairs and probe commits. Keep the primary workspace and separate report work intact; integrate final scoped fixes only after checking that their original source files have not changed concurrently.

The PR description will explain the actual engineering changes, tests, 370 explicitly accepted engineering-only findings, missing credentialed release collector and legacy database incident. It will use the required change-contract sections. No independent approval or whole-project production readiness will be claimed. The owner can inspect the exact candidate before authorizing publication.

## Requested branch policy

Retain strict required contexts `frontend quality` and `backend quality`, administrator enforcement, disabled force pushes and disabled branch deletion. Require a PR with zero external approvals for this sole-owner project, and require conversation resolution. Do not require an unavailable independent reviewer or fabricate a review. CODEOWNERS identifies the actual sole owner; it is not a substitute for independent review. Do not change repository visibility, billing, Actions repository policy or production secrets.

## Hosted verification

Run the reviewed provider-free workflow on the exact PR head. Required jobs cover policy/secrets, frontend, backend, negative probes, fresh acceptance, real image build/startup/provenance/scanning and the final required aggregate. Record actual run/check URLs, head SHA, artifact hashes and conclusions. Inspect hosted branch protection separately from workflow success.

Create one bounded deliberate failing probe revision in this branch, observe the failed required context/merge blocking, and revert it with a normal follow-up commit. No force push or merge. Then verify every required job against the final exact head. Repair genuine CI portability failures within the reviewed Stage 2 scope and publish normal follow-up commits; preserve failure evidence. Retain run-specific artifacts for seven days and keep their access private. Final evidence-only follow-ups may record actual observed hosted results.

## Remaining separate boundaries

This publication decision cannot approve deployment, clinical use, a new provider account/budget, release of uncertain quota reservations, protected-database operations or legacy backup cutover. The credentialed collector and release environment need their own concrete account/budget/guard decision. The existing risk approval covers engineering only through 22 December 2026. Any new unmatched finding blocks the security job until reviewed. If GitHub plan/permissions prevent required protection, report that condition rather than claiming enforcement.

The Stage 2 prompt explicitly withholds automatic publication and branch-policy authorization; this prepared plan is the required final approval point for those actions.
