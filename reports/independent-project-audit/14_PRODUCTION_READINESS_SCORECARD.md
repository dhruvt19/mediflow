# 14 — Production Readiness Scorecard

## Method

Three independent dimensions per category, each 0–100: **I** implementation completeness (required behaviour exists in code), **E** end-to-end functional verification (demonstrated in this audit by execution; unverified behaviour receives no E credit), **P** production readiness (security, reliability, operability, scalability and governance criteria for real deployment). Category weights follow the audit brief; no category was excluded (billing is out of PRGD scope and is therefore *not* credited to Core). Inside Core, FR-004 (documentation) is weighted ×2 and FR-003 (RAG) ×1.5 because they are the product's core value; all other FRs ×1. Scores are judgements anchored to the evidence in reports 03–13; given sample sizes, read them as ±3–5 points.

## Weighted overall

| Category | Weight | I | E | P | Basis |
|---|---|---|---|---|---|
| Core functionality | 25% | 81.3 | 61.8 | 39.5 | FR-001..FR-008 weighted (FR-004 ×2, FR-003 ×1.5) from the traceability matrix |
| AI and RAG reliability | 20% | 80 | 45 | 20 | Real integration; output quality/reliability defects (AUD-001..005) |
| Backend and data integrity | 15% | 88 | 85 | 55 | 2,700+ backend tests pass; migrations reversible; integrity races |
| Frontend and integration | 10% | 88 | 80 | 50 | Build/lint/types/213 tests; browser flows verified |
| Testing and QA | 10% | 75 | 60 | 45 | Large suites but CI excludes 1,303 DB tests; no E2E |
| Security and privacy | 10% | 70 | 65 | 30 | RBAC/JWT/XSS/SQLi verified; registration/audit/PHI/infra gaps |
| DevOps and reliability | 5% | 65 | 55 | 25 | Hardened images/CI; no production platform |
| Code quality and documentation | 5% | 75 | 70 | 50 | Ruff clean; mypy debt; doc drift |
| **Weighted total** | 100% | **79.8** | **64.0** | **38.4** | |

Core sub-scores (FR-001…FR-008, weights 1,1,1.5,2,1,1,1,1): I 81.3, E 61.8, P 39.5 — see `08_FEATURE_TRACEABILITY_MATRIX.md`.

| Headline | Value |
|---|---|
| Overall implementation completion | **≈80%** (range 78–82) |
| Remaining implementation | **≈20%** |
| Verified functional completion | **≈64%** (range 60–67) |
| Core feature completion (I / E) | **81% / 62%** |
| Production readiness | **≈38%** (range 34–42) |
| Assessment confidence | **Medium** |

## Component scorecard

| Component | Implementation % | Verified % | Production % | Status | Major issues |
|---|---|---|---|---|---|
| Frontend | 88 | 80 | 50 | WORKING WITH LIMITATIONS | No security headers/CSRF origin checks; error-as-empty; cross-patient detail pages |
| Backend | 90 | 85 | 55 | WORKING WITH LIMITATIONS | Lease lockout; header 500s; void/payment race; LLM calls inside transactions |
| API integration (FE↔BE) | 92 | 85 | 60 | WORKING WITH LIMITATIONS | No contract tests; hand-written TS types; BFF IP not forwarded |
| Database | 90 | 88 | 55 | WORKING WITH LIMITATIONS | TRUNCATE bypass; owner role; 27 unindexed FKs; no automated backups |
| Authentication | 80 | 85 | 35 | WORKING WITH LIMITATIONS | Open registration; weak passwords; no MFA/SSO/revocation |
| Authorization | 85 | 80 | 50 | WORKING WITH LIMITATIONS | Admin clinical decisions; divergent patient rules; cross-patient refs |
| AI & LLM integration | 85 | 55 | 20 | PARTIAL | Drafts lose/corrupt content; 6/31 provider failures w/o backoff; PHI sent |
| RAG pipeline | 85 | 65 | 30 | WORKING WITH LIMITATIONS | No relevance threshold; knowledge not cited in drafts; CPU-bound |
| Vector database (Qdrant) | 90 | 90 | 50 | WORKING | JWT RBAC + API keys verified; tmpfs/test-only persistence; no backup/HA |
| Search infrastructure (Elasticsearch) | 90 | 90 | 50 | WORKING | Auth + least-privilege roles verified; single node; no snapshots |
| Document processing | 45 | 40 | 20 | PARTIAL | Markdown corpus only; uploads opaque; no PDF/OCR/VLM |
| Core functionality (FR-001..008) | 81 | 62 | 40 | PARTIAL | FR-004 broken; FR-006/FR-008 partial |
| Testing | 75 | 60 | 45 | PARTIAL | 1,303 DB tests outside CI; no browser E2E; mocks hide contract drift |
| Security | 70 | 65 | 30 | PARTIAL | 108 HIGH image advisories accepted; no TLS/MFA; audit gaps |
| Performance | 60 | 50 | 25 | PARTIAL | RAG 0.8 req/s; p95 12.6 s at 10 concurrent |
| Code quality | 75 | 70 | 50 | WORKING WITH LIMITATIONS | 316 mypy errors; god classes; ruff clean; 73 tracked pylint debts |
| DevOps | 65 | 55 | 25 | PARTIAL | Strong CI; no deployment target, monitoring, alerting, DR automation |
| Documentation | 70 | 40 | 35 | PARTIAL | Very extensive but historical/contradictory; low verified accuracy |

## Comparison with prior (Codex) estimate

The prior historical estimate in `RELEASE_SCOPE.md` / Stage 2 report was 79.75% I / 66.5% E / 42.75% P (explicitly not recomputed after Stage 2). This independent computation lands close on implementation (≈80) but lower on verification and readiness, mainly because live execution showed the AI documentation output is not fit for purpose (AUD-001/002) and the provider-lease lockout (AUD-004) — neither is visible in the provider-free CI evidence.

## Unverified scope and limitations

- LLM behaviour sampled with 31 provider attempts on one model (`openai/gpt-oss-120b` via Groq) — small n; prompt-injection resistance n=1.
- Docker production images were not rebuilt or rescanned in this audit (prior hosted evidence cited). `pip-audit` not re-run.
- Execution host was Windows 11 with Python 3.12.2 / Node 22.19 / torch 2.14 (canonical: Linux, 3.12.16, 22.23.5, torch 2.15).
- Medication and counselling modules verified only by the legacy DB test suite, not live.
- Clinical validity of any AI output is **not assessed** (requires qualified clinical reviewers).
- No production or staging environment exists to verify NFR-003/005/006/010-014; these score near zero by design, not by test failure.
