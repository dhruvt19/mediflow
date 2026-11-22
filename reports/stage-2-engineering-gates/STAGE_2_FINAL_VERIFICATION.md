# Stage 2 final engineering verification

Decision: **PASS under the explicitly approved synthetic engineering contract**, 23 November 2026, Asia/Calcutta. All eight Stage 2 tasks and all five guarded release gates are complete for source `a385ec20a91f054db1dc8d4b8860f6049b2862dc`. The independent hosted validator passed. Production deployment and clinical use remain unapproved.

This report supersedes the earlier blocked closeout, retained verbatim in `STAGE_2_VERIFICATION_2026-11-22_PRE_CLOSEOUT.md`. Later documentation/evidence commits attest this selected source; they do not inherit its exact-head live verification. No runtime, workflow, dataset, threshold or dependency change is included in this closeout.

## 1. Executive summary

MediFlow now has constrained clean environments, mandatory failure-sensitive CI, isolated receipt-bound acceptance resources, actual image build/startup/security inspection, an incremental typing/static-analysis boundary, enforced change documentation and a real guarded provider-evaluation collector. Missing, skipped, cancelled, failed or altered mandatory evidence fails closed.

Actual exact-source proof: [ordinary CI](https://github.com/dhruvt19/mediflow/actions/runs/45056085182), [live collection](https://github.com/dhruvt19/mediflow/actions/runs/45057676902), [independent release validation](https://github.com/dhruvt19/mediflow/actions/runs/45060090282). All succeeded. LLM generation, real embedding/reranking, authenticated RAG, owned database lifecycle and the defined complete-response smoke workload worked in these executions. This does not certify every workflow or clinical quality.

## 2. Repository baseline

Original branch: `codex/stage-1-security-and-admission`; original commit: `e9726a6b337feb24e740ef3539d5ceb8163c0637`. Preserved input checkpoint: `30a0458c29289245c57258d7bdec27e62ef643c6`. Private preservation contains 917 input files, raw diffs, a Git bundle and 35 original container definitions. All 43 sealed Stage 0 raw files and 81 unrelated project-report files remain unchanged.

Implementation branch `codex/stage-2-supplemental-release` reached the selected protected merge above through PRs 1 and 2. Documentation/evidence closeout uses `codex/stage-2-evidence-closeout`. Canonical hosted environment: Linux amd64, Python 3.12.16, CPU Torch 2.15.0+cpu, Node 22.23.5, npm 10.9.9. Native Windows Python 3.12.2/Torch 2.14 checks are supplemental. Actual immutable image identities and installed provenance are retained; mutable vulnerability feeds prevent a byte-identical security-result claim.

## 3. Task completion

- **S02.01 PASS:** canonical clean installs, locked/constrained runtime graph, frontend/backend builds, runtime identity and real image startup verified.
- **S02.02 PASS for approved engineering scope:** full installed graph and actual-image scans executed; exact residual-risk ledger is explicitly accepted for engineering only. No clean-image or production-security claim.
- **S02.03 PASS:** strict required frontend/backend checks, all-seven-job aggregation, PR/conversation requirements and administrator enforcement active; real failure/revert demonstrated.
- **S02.04 PASS:** provider-free CI and credentialed manual release evaluation are separate. Actual collector and independent validator passed all five exact-source gates under signed owner approval and retained cumulative accounting.
- **S02.05 PASS:** fresh owned PostgreSQL/search/vector acceptance, real pinned retrieval models, migrations, lifecycle, transaction rollback/commit, checkpoints, security and frontend transport verified. Cleanup is receipt/identity bound.
- **S02.06 PASS:** twelve executed negative probes, artifact-tamper/bundle-escape/replay/accounting regressions and an actual hosted failing revision prove failure propagation.
- **S02.07 PASS for agreed incremental boundary:** all original 84 Pylint diagnostics triaged; 73 tracked findings remain, no new/worsened debt or error/fatal diagnostics; four strict mypy files pass. Contextual Sonar source review/remediation completed, with successful PR analysis for the identical merged tree.
- **S02.08 PASS:** sole-owner CODEOWNERS, mandatory PR sections, CommonMark/change-contract validation and actual hosted policy enforcement implemented. Owner-authorized agent review is identified honestly; no independent human sign-off is invented.

## 4. Files modified

`STAGE_2_FILES_CHANGED.md` inventories every scoped created, modified or removed path relative to the preserved input and explains its purpose. `evidence/scoped-file-changes.json` hashes canonical staged Git blobs; self-referential inventories have null hashes. `evidence/evidence-manifest.json` binds curated evidence bytes. Unrelated report work, private credentials, account SQLite stores, medical-data dumps and forensic archives remain excluded.

The documentation closeout retains the frozen live bundle, byte-identical raw gate reports, actual approvals and independent verification. The signed source remains the selected `a385ec2` revision rather than a later attestation commit.

## 5. Build and test evidence

- Hosted offline backend: **1,440 executed passes**, zero failures/errors; one explicitly optional historical replay NOT_RUN, never counted as a pass. Native offline: 1,441 passes plus 14 separate isolation guards.
- Frontend: **209 passes**, zero skips; strict TypeScript, lint and production build pass.
- Connected real retrieval: **28 passes**; separately labelled fake/hash SDK plumbing: five passes. Lifecycle: **23 passes**; security: **199 passes**; real frontend/PostgreSQL transport: one pass. No connected skips.
- Repository scripts: 36 passes; real negative probes: 12. Actual production images build and pass nonroot provenance, synthetic startup and full scans. Full installed Python graph: 150 covered distributions, no mismatches or known package advisories.
- Live provider: **58 new complete responses**, **76 cumulative attempts** including the retained original 18. Zero uncertain test outcomes. Conservative cumulative reservation: **931,511 tokens and USD 0.279838**, within the approved two-million-token/USD-1 ceilings. Reservation is not the actual invoice.
- Live model regression: **18 cases**, unchanged configured hard safety gate PASS, zero gating failures. **17 informational failures remain:** 12 missing required facts, four missing citations and one regeneration regression. They were already informational under the unchanged configuration; they are recorded for later quality work, not called successful assertions. Semantic judge remains disabled; no clinical validation inferred.
- Real authenticated retrieval: **20 samples, p95 1,747.54 ms <=2,000 ms**. Complete live query-generation/RAG/documentation pipeline: **20 samples, p95 5,095.12 ms <=8,000 ms**; every sample passed schema/safety checks. Cold model warmup: 6,349.84 ms, reported separately. Requests were sequential, with rate-limit pacing outside the timed pipeline. No 500-concurrent-encounter certificate.
- Live database: 23 executed lifecycle tests, zero skips, verified owned cluster, checkpoint persistence, zero rolled-back rows and one committed row visible across connections.

Reproduction commands are in `docs/stage-2/ENVIRONMENT_COMMANDS.md`. Full signed/hash-bound report set is preserved in `evidence/final-live-immutable-bundle.zip`; raw reports use the `final-live-` prefix. `evidence/final-live-independent-verification.json` records independent verification. Downloaded collector and validator bundles were byte-identical for every retained file.

## 6. Security and dependency findings

Actual image scans retain **316 backend +54 frontend advisory instances**, including **108 HIGH and zero CRITICAL**. The exact 370-entry sole-owner risk ledger applies through **22 December 2026**, for synthetic development/provider-free engineering only. Accepted risk is not remediation; production remains unapproved. Dependency identity/version/severity/rationale changes or expiry require a fresh decision. Installed-graph audit and image layer results remain separate.

Source fixes include bounded evidence paths, receipt-bound Docker execution, exact dependency-decision inputs, wheel-only third-party Python installation and npm lifecycle-script restrictions. Six original and one relocated duplicate Sonar false positives received individual flow-based rationales; 16 genuine installation findings were fixed. No blanket source exclusion or quality-profile weakening occurred.

PR 2 SonarCloud check **137306688195 PASS** analyzed `b381aa29a4c9c6a2572511a403e583ea47983c08`, whose tree exactly equals selected merge `a385ec2` (`2e2ac901b73581e6aafc495eec07a6fb5f91ccf6`). Master check **137311814792 CANCELLED**, not PASS. Earlier full master analysis exceeded organization capacity (95,998 lines versus 50,000); a full-branch cloud scan is unavailable on the current plan. The owner-approved supplemental plan explicitly discloses this limitation. PR success is changed-source evidence, not an invented complete master analysis. No billing or visibility change occurred.

Native GitHub required environment reviewers are unavailable on the private repository plan. The owner explicitly approved the recorded alternative: exact-source Ed25519 authorization, authenticated owner-only protected-branch manual dispatch, single-use admission, cumulative accounting and all actual gates. The unavailable original requirement remains documented.

## 7. Static analysis improvements

Original Pylint count: **84**; current tracked count: **73**, zero error/fatal and no new/worsened debt. The individual triage retains fixed findings, explicit justifications and unresolved work; 73 does not mean zero debt. Import-cycle identity follows actual directed edges/count, not an unstable reporting anchor. Strict mypy covers four agreed LLM/RAG contract/health files with normal import following, not the whole backend. Ruff lint/format, import checks, actionlint and workflow/change rules pass. Original approved Stage 0 validators were not rewritten to silence style warnings.

## 8. CI/CD enforcement

Selected exact source: **`a385ec20a91f054db1dc8d4b8860f6049b2862dc`**. Ordinary CI **45056085182**: all seven jobs PASS. Actual collector **45057676902**: PASS. Independent release validator **45060090282**: PASS. Signed nonce `e943d41efbe908d03a5112e4b5a4298e` binds exact source, account fingerprint, candidate dataset/configuration, limits and actual owner decision.

Strict required GitHub Actions contexts are `frontend quality` and `backend quality`; the aggregate requires every mandatory prerequisite to succeed. PRs, conversation resolution and administrator enforcement remain active, external approval count is zero for the sole owner, and force-push/deletion are disabled. Real negative hosted run **44956169909**, head `260e0c60d26439ba98bf77d90cfbdbe72f52a0bd`, failed frontend TS2322 and the required backend aggregate; normal revert `f4fa7c271e9bcc8e3cb05ab358e7645ef27f6468` retained. No protection bypass.

The first hash-mismatched live authorization was rejected before provider collection. The first admitted 1.4.0 run retained a real model hard failure and 18 completed charged attempts. Agent-visible contradictory source was missing from a fixture. A proposed oracle-derived adapter fix was rejected by existing tests and removed. Explicitly authored, separately versioned **1.5.0** repaired eight synthetic source witnesses while preserving original case IDs, labels, tags and thresholds. Original 1.4.0 bytes, default selection and failed evidence remain unchanged. No direct improved-score comparison or clinical/default-dataset promotion is claimed.

The owner approved the supplemental plan verbatim, one renewed 30-minute window and cumulative **90** attempts; original 18 attempts/226,912 tokens/USD 0.067223 remained charged. The signed amendment and old policy/start/counters are archived in the same account store. No counter reset, refund, uncertain-lease release or unapproved limit increase occurred. All three original developer-account uncertain leases remain intact; the explicitly separate test account supplied this proof. The default developer account remains held pending legitimate reconciliation.

## 9. I/E/P assessment

Stage 2 implementation and specified engineering verification are complete under the recorded owner-approved contract. The defined real LLM/RAG/database and performance smoke gates are verified. Production readiness for the whole application remains incomplete: residual image risk, 17 informational quality failures, broader retrieval/clinical acceptance, concurrency, operations and later roadmap stages remain.

Historical whole-project **79.75% implementation, 66.5% E2E verification and 42.75% production readiness have not been recomputed**. Original weights are unchanged. Stage 2 PASS does not change those to 100% or certify all application behavior.

## 10. Final stage exit decision

**PASS for Stage 2's approved engineering scope.** All S02.01-S02.08 tasks, actual hosted checks, guarded live gates, mandatory owner decisions and independent exact-source validation are retained. The final owner approved the engineering scope, risk ledger, private-repository environment alternative and supplemental measurement/budget amendment. Agent execution and technical review are delegated; no separate human reviewer or production/clinical approval is invented.

Final non-destructive legacy disposition: retain the stopped damaged original, checksum-verified archive and isolated validated salvage candidate in quarantine. No cutover, loss acceptance, reset or original-volume repair. All 21 restored user tables match the explicitly reconstructed read-only snapshot by counts/data digests; owners/ACLs/locales and heap/index checks pass. This establishes structural salvage only, not pre-incident business completeness or Stage 0 RPO compliance. The root cause remains unestablished. Any later promotion needs a separate data-recovery decision. This closes the engineering disposition without claiming the original legacy database is healthy.

Configured application database 5545 retains cluster identity `7703449829303410722` and 27 public tables. Authenticated search/vector stores each retain 43 records and reject anonymous access. Protected PostgreSQL 5543 is running healthy. Quarantined salvage container `e6371b85539201254cfa08db0ebe8bf62d03df33e4edf3c43d2abb7616dd44d9` is stopped, network `none`, with no published ports. Original volumes, backups, source archives and three uncertain developer reservations remain retained. No production or clinical deployment occurred.

## 11. Next-stage readiness

Stage 3 engineering work may begin from the selected verified candidate and the preserved release contract. Carry forward the 17 informational model-quality failures with actual case-level evidence; do not promote 1.5.0 or change quality thresholds without explicit review. Keep the dependency risk expiry, remaining Pylint debt, cloud full-analysis capacity limit, legacy quarantine and default-account hold visible. Provision fresh isolated resources for each verification; never reuse protected databases as acceptance targets.

Subsequent source changes require all ordinary CI and new exact-source release verification when relevant. This closeout is evidence for one selected source and workload, not a perpetual certification. No Stage 3 implementation, production deployment, clinical use or protected-database cutover is included.
