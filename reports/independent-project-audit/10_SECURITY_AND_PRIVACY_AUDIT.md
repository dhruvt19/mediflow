# 10 — Security and Privacy Audit

Defensive review within the local project and disposable test environments only. No credentials or real personal data appear in this report. Regulatory compliance (HIPAA, GDPR, India DPDP) **cannot be claimed** from this review.

## 1. OWASP-aligned summary

| Area (OWASP Top 10 / ASVS) | Status | Evidence / issue |
|---|---|---|
| A01 Broken access control | **Partial** — doctor isolation verified (404 non-disclosing); gaps: admin clinical decisions (AUD-015), cross-patient references (AUD-013), divergent patient rules (AUD-024), UI cross-patient pages (AUD-014) | 09 §2 |
| A02 Cryptographic failures | No TLS or at-rest encryption configured anywhere (NFR-005); bcrypt cost 12 for passwords; HS256 JWT | AUD-038 |
| A03 Injection | SQL fully parameterised (probe inert); stored XSS rendered inert by React; **prompt injection**: delimiter not escaped (AUD-020), model resisted 1 attempt | 09 |
| A04 Insecure design | Open clinician self-registration (AUD-006); permanent provider lockout (AUD-004) | 09 |
| A05 Security misconfiguration | No browser security headers, `X-Powered-By` exposed (AUD-017); `/docs`, `/metrics`, `/knowledge/health` public; config fails open if `APP_ENV` unset (AUD-025) | header probe |
| A06 Vulnerable components | npm audit 0; Python advisories not re-run here; **images: 108 HIGH accepted** (prior evidence, AUD-036) | 07 §6 |
| A07 Identification/authentication | Login throttle 10/min/IP works but is shared via BFF (AUD-009); weak password accepted; no MFA/SSO, no revocation (AUD-041) | 09 §1 |
| A08 Software/data integrity | Pinned digests, wheel-only installs, signed release evidence in CI — strong supply-chain posture | Dockerfiles, CI |
| A09 Logging/monitoring | Audit trail misses denials, reads, downloads and AI executions (AUD-007); logs lack messages/stack traces (AUD-028) | 09 |
| A10 SSRF | No user-controlled outbound URLs found | static |

## 2. Detailed controls

| Control | Finding |
|---|---|
| Authentication | Email/password, bcrypt, JWT 30 min, `alg` pinned (`alg:none` and tampered tokens → 401 verified). `POST /auth/register` public. |
| Session management | httpOnly, SameSite=Lax cookie set by BFF (verified not readable by JS); logout clears cookie only (no server-side invalidation). |
| Authorization/RBAC | Two roles (admin, doctor); service-level scoping; admin cannot finalize documents (verified) but can decide clinical proposals (defect). |
| Input validation | Pydantic everywhere; payload limits on clinical routes (3 MB intake → 413 verified); headers unvalidated (500 on long Idempotency-Key). |
| File upload | Allow-list by declared MIME, 25 MB cap (413 verified), path-safe storage, `nosniff` + attachment disposition on direct API; **no magic-byte check** (MZ-as-PDF accepted) and no malware scanning (AUD-018). |
| CORS | Explicit origin list; unlisted origin rejected (verified). |
| CSRF | BFF relies on SameSite=Lax only; no Origin/Referer verification (AUD-017). |
| Rate limiting | Login 10/min, API 300/min, AI 20/min per subject, provider budgets — enforced (verified); single-host SQLite. |
| Secret management | Secrets in gitignored files (`secrets/`, `backend/.env`); no secrets found in tracked files or git history (pattern scan); production validator refuses placeholder secrets when `APP_ENV=production`. |
| Database permissions | App is schema owner; TRUNCATE bypasses audit immutability (AUD-039). |
| Infrastructure exposure | Compose binds to 127.0.0.1 (good); ES/Qdrant require auth (verified). |

## 3. Healthcare / privacy-specific

| Topic | Finding |
|---|---|
| PHI sent to third parties | Documentation prompts include name, DOB and full intake; sent to an external LLM provider; no BAA/DPA evidence (AUD-008). |
| Data minimisation | Not applied to prompts; free-text clinical content copied into immutable audit metadata (AUD-050); idempotency table retains response bodies with PHI indefinitely (AUD-040). |
| Audit logging | Mutations audited in-transaction; reads/denials/AI calls missing; no export (AUD-007). |
| Access restrictions | Doctor scoping enforced; history service exposes other doctors' finalized notes (AUD-024). |
| Encryption | Not configured in transit or at rest (local). |
| Retention/deletion | No retention policies or purge jobs; audit table cannot be pruned by design. |
| AI content safeguards | Strong: AI drafts labelled "AI generated / not final", Assessment/Plan blocked from model content, mandatory doctor approval, finalize doctor-only, regeneration bounded. Weak: pre-visit narrative shown as "grounded" when not (AUD-010); proposal rationale not safety-checked (AUD-042). |
| Cross-user leakage | No cross-patient leakage observed in RAG (patient data never indexed; security acceptance 199/199 pass). |

## 4. Positive security engineering worth preserving

Digest-pinned images, non-root containers, wheel-only dependency installs with constraints, npm lifecycle scripts disabled, secret scanning and actionlint in CI, owner-signed release evidence, receipt-bound disposable test infrastructure that refuses protected databases, strict error envelopes that never leak internals.

## 5. Severity summary (security/privacy subset of the register)

P1: AUD-004, AUD-006, AUD-007, AUD-008, AUD-009 · P2: AUD-012…AUD-019, AUD-020, AUD-024, AUD-025, AUD-036, AUD-039, AUD-042 · P3: AUD-040, AUD-041, AUD-050.

## 6. Score

Security & privacy: I 70 · E 65 · P 30.
