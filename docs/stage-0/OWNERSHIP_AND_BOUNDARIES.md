# Ownership, environment and threat contract

**Current: S0-RC-4, full Stage 0 PASS under the user's explicit sole-owner final approval.** All seven tasks remain in scope. Prior separate-stakeholder pending language is historical and superseded for this personal project's Stage 0 governance; no independent professional approval is claimed. Production/patient-data use remain BLOCKED. See [approval and governance amendment](SOLE_OWNER_APPROVAL.md).


S0-RC-1. Every owner below is a **role-based pending assignment**; no verified named operational custodian/signature was found. This is an accountability proposal, not a grant of authority to maintain shared infrastructure.

## Task responsibility and accountability

- S00.01: TL responsible/accountable baseline; DBA/SRE consult protected storage.
- S00.02: TL responsible tracing; PO accountable requirements; CR approves clinical interpretation.
- S00.03: TL responsible state specification; CR accountable clinical semantics; PO terminology; Security authorization review.
- S00.04: SRE responsible topology; Security accountable trust boundary; Privacy/Legal and CR approve data processing; PO selects release track.
- S00.05: TL responsible/accountable architecture; PO/CR/SRE sign amendment.
- S00.06: Performance engineer/TL responsible measurements; SRE accountable budgets/recovery; Accessibility reviewer responsible manual review; CR accountable clinical UAT.
- S00.07: TL responsible ledger; PO accountable named staffing; SRE/Security accountable environment access.

Components: TL owns API/frontend/graph integration; Knowledge engineer responsible corpus/retrieval and CR accountable corpus suitability; DBA responsible domain/checkpoint schema/migration and SRE accountable recovery; SRE responsible deployment/monitoring/incident/rollback and release operator authority; Security responsible access/secrets/vulnerability response; Privacy/Legal accountable retention/consent/provider/regulatory interpretation. Release approval jointly PO+TL+CR, with mandatory Security/SRE/Privacy controls; no single agent sign-off replaces them. Backup keys and incident revocation require a named primary and deputy before go-live.

Audit ledger (prior severities preserved, all OPEN pending verification):

- A01 P1 uncertain provider leases: TL responsible; SRE accountable; reconcile only confirmed terminated requests, retain quota evidence.
- A02 P1 destructive knowledge replacement: Knowledge engineer responsible; TL accountable; prove old-corpus survival on embedding/index failure.
- A03 P1 anonymously exposed shared search/vector: shared-service owner responsible, Security accountable, both unassigned; coordinate maintenance rather than changing live resources.
- A04 P1 disposable deployment lacks full AI path: SRE responsible; TL accountable; approved artifact/provider provisioning and complete rehearsal.
- A05 P2 missing container corpus; A06 P2 version helper packaging: TL responsible/accountable; image execution tests.
- A07 P2 misleading knowledge health: TL responsible; SRE accountable; meaningful dependency readiness acceptance.
- A08 P2 dependency advisories: Security responsible/accountable; fresh exact-environment scans and reviewed disposition.
- A09 P2 embedding identity invariant: Knowledge engineer responsible; TL accountable; model/corpus fingerprint mismatch rejection.
- A10 P1 file deletion loses bytes before DB commit: TL responsible/accountable; transactional/recoverable file lifecycle plus fault proof.
- A11 P2 PRGD scope/approval mismatch: PO responsible/accountable; CR/TL sign D01/D02/D07.
- A12 P2 no matching hosted CI run: TL responsible; release operator accountable; hosted exact-head gates after authorized publishing.
- A13 P2 largely unverified production NFRs: SRE responsible/accountable; Security/CR co-sign relevant controls, D03–D06.
- A14 P3 drift/static analysis debt: TL responsible/accountable; preserve existing reports; reconcile acceptance and scoped lint. Broader root-relative Ruff failure retained, canonical CI check passes.
- A15 P2 precision denominator: Knowledge/evaluation engineer responsible; TL accountable; agree metric definition before comparing scores.
- A16 P2 out-of-domain evidence falsely found: Knowledge engineer responsible; CR accountable clinical abstention; labeled negative-set evaluation.

Evidence source: [independent audit](../../reports/independent-audit-2026-11-19/PROJECT_AUDIT_REPORT.md). Severity is inherited, not an assertion these findings were reproduced in Stage 0. New S0-R01 P1 static risk: action gate lacks finalized/content-version binding (D02), TL responsible/CR accountable; no new exploit reproduction. Production release remains blocked by mandatory controls even where inherited severity is P2.

## Environment isolation and protected resources

Local development: synthetic records only, user-local secrets, loopback network, explicitly owned databases/indexes/file roots/SQLite store. Shared existing services are protected until custody verified. CI: no real secrets/provider/DB/network, unused port 9 offline targets and transport guard; generated synthetic credentials only; temporary storage and least-privilege GitHub token. Connected CI must provision its own disposable identity-verified DB/search, never inherit developer `.env.test`.

Staging proposal: separate cloud account/project or equivalently enforced private boundary, separate service identities, secret vault namespace, database cluster, search indexes, object/file storage, traffic ledger, encryption keys, logs and deployment configuration; synthetic/de-identified data only with approved re-identification risk review. Production proposal: independent hospital-approved accounts/identities/network/DB/storage/vault/keys/log permissions, real data only after all required reviews. No copies of production credentials into development/CI, no bidirectional production DB access, no shared admin login. Staging/production do not yet have approved or demonstrated resources.

PostgreSQL 5543, legacy search 6333/9200 and all existing shared services remain protected. No restart, drop/truncate, schema initialization, migration rewrite, volume replacement, port reassignment, credential rotation or shared-data mutation performed. `backend/app/db/safety.py` and guarded harness enforce portions of this boundary; ports alone are not proof of ownership. Existing disposable stack uses loopback 5565/5566/8086/9266/6366/3006 with labels/cluster identity; do not operate it during another person's test. Stage 0 only queried Docker version/image metadata, never container environment/log secrets.

## Required production decision fields (all pending D03/D04/D08)

Infrastructure: provider/account, geographic region/residency, private subnets/firewalls/egress, TLS edge, DB service/HA/encryption, search network/authentication, attachment/object storage and recovery, centralized log/monitoring system, backup location/retention, primary/deputy recovery owner. None is selected by this agent.

Identity: hospital IdP/OIDC/MFA; doctor/admin permissions and relationship policy; audited break-glass administrative access; operator least privilege; workload identity/mTLS or equivalent service-to-service authentication; separate deploy/migrate/backup roles; joiner/mover/leaver and emergency revocation runbooks. Current password/JWT and in-process MCP caller metadata are not production federation/workload identity.

Secrets: vault provider/namespace, key access policy, rotation cadence/owner, distinct environment credentials, audit of access, incident revoke+replace+session/token invalidation, rollback without restoring compromised keys. Local ignored .env/ACL files are baseline/dev controls, not an approved secret-management solution.

AI: approved provider/model/revision/endpoint/region; provider training/use/retention/deletion terms, subprocessors and signed data agreements; minimum-necessary synthetic-only input until PHI authorization; model/prompt/corpus provenance; bounded tool allowlist; timeout/quota/grounding failure visible and fail closed; no fallback without independent approval/evaluation. Exact output disclosure/export retention and provider incident obligations pending.

Clinical data: classify patient demographics/records/documents/uploads as restricted clinical information; tokens/keys restricted secrets; hospital policies internal controlled corpus; redacted operational telemetry confidential. Approve purpose/consent/authorization and minimal fields; clinical/audit/file/provider/log retention and legal hold/deletion; at-rest/in-transit encryption and key custodian; access audit and periodic review. Determine applicable jurisdictions/regulatory requirements with Privacy/Legal. No HIPAA/GDPR certification or clinical validation is asserted.

## Initial threat review

T01 Unauthorized patient access / broken object authorization: current JWT+active user, role dependencies, encounter/patient scoping; residual appointment-based broad access, admin scope and denied-audit completeness. Security accountable; D01 permission grid and cross-user negative tests required.

T02 Cross-user/cross-tenant retrieval exposure: no documented multi-tenant isolation contract; relational care scoping is not tenant isolation. Treat deployment as one approved institution until tenant keys/query/index/storage/identity isolation and adversarial tests exist. Security/TL accountable, D03/D04. No multi-tenancy claim.

T03 Prompt injection / tool misuse: output schema/grounding and closed read-only in-process MCP capability registry, deterministic typed action dispatch. Residual malicious corpus/intake, forged remote metadata and future external write escalation. TL responsible/Security accountable; approve trust labels, corpus intake review and injection negative tests. No remote MCP exposure without real authenticated actor binding.

T04 Sensitive-data/provider/log leakage: ignored env templates, restricted baseline backup, redaction/structured logs are scoped defenses. Residual checkpoints/revisions/files/raw provider evidence and external egress retention. Privacy/Security accountable; data mapping, minimum fields, exact-head secret scan, retention/access policy and signed provider terms required. Never infer absence of secrets from ignored files alone.

T05 Insecure retrieval / corpus poisoning: deterministic chunks/citations and authorized API, but A02 replacement loss, A09 model identity and A16 irrelevant evidence remain. Knowledge/TL responsible, CR accountable relevant/no-match claims. Require approved corpus provenance/version retention, atomic/recoverable replacement and labeled adversarial negatives.

T06 Model misinformation / clinical overreliance: deterministic grounding, insufficiency markers and human review offer bounded safeguards; lexical/schema tests are not clinical entailment/efficacy proof. CR accountable; no diagnosis/prescribing, source-visible draft labels, exact reviewed revision, clinical UAT and no-match behavior required.

T07 Workflow authorization bypass / unsafe action: assigned-doctor graph decision and explicit local request are current controls; action gate lacks finalized/version binding, graph/domain commits differ, admin graph-rejection semantics unresolved. CR/Security accountable; D02, stale-edit/concurrent-review/uncertain-commit drills and external receipt/compensation contract before writes.

T08 Search/network/secrets exposure: Compose source loopback/security differs from audit's observed anonymously exposed existing resources (A03). Editing Compose alone does not fix running shared services. Shared owner+Security must approve network/auth/TLS maintenance and fresh external reachability/auth tests; Stage 0 makes no live exposure remediation claim.

T09 Data loss and recovery: append-only DB audit and local action transaction safeguards coexist with A10 bytes/DB split, A02 dual-index replacement and unverified backup/WAL. DBA/SRE accountable; independent canary PITR and attachment/index restore with measured RPO/RTO required.

T10 Availability/resource abuse: quota/admission/timeouts and finite retries exist; A01 uncertain leases, local SQLite/multi-host scaling and health blind spots remain. SRE accountable; reconcile leases safely, approved capacity/load/failure tests and dependency-aware alerting. Never disable quota or delete evidence to obtain a green health check.

Every residual risk stays OPEN until owner signs remediation or approved residual-risk acceptance with evidence/version/expiry. The agent's ledger is not risk acceptance.

## S0-RC-2 closeout reference

This original technical analysis/measurement proposal is preserved. Current engineering selections and required human acceptance are recorded in [APPROVAL_PACKET.md](APPROVAL_PACKET.md), [decision-register.json](decision-register.json), and [SCORING_CONTRACT.md](SCORING_CONTRACT.md). The immediate boundary is synthetic owned engineering resources; all original production controls remain mandatory. No target is measured as achieved, human reviewer appointed, clinical policy approved or production resource commissioned by this document update.

## Current ownership and deployment selections - S0-RC-2

This section supersedes earlier unselected engineering-default fields. The requesting user is the actual project decision contact and approved the scoped engineering plan; their personal identity and professional qualifications were not supplied. Codex performs delegated technical preparation, not human release approval. Each original role-based task owner remains accountable for their component; qualified clinical, security/privacy, technical-lead and SRE/DBA people and primary/backup custodians are not yet appointed.

Selected technical target: AWS Mumbai/ap-south-1 with Cognito OIDC broker/federation, private ECS application/worker boundaries, private PostgreSQL/search/vector stores, S3 and managed key/secrets/telemetry. See [selected architecture](PRODUCTION_REFERENCE_ARCHITECTURE.md). Actual account ID, institutional IdP, staff identities, provider/retention/data acceptance and funded on-call coverage are not present. This is design selection, not demonstrated staging/production isolation. Existing shared resources and PostgreSQL 5543 remain protected. No services were changed by this closeout.
