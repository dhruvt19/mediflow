# 13 — Code Quality and Technical Debt

## 1. Measured quality signals

| Signal | Value | Source |
|---|---|---|
| Application code | backend `app/` ≈50.1k LOC (of which evaluation 17.7k, LLM 3.8k, RAG 2.4k, orchestration 1.1k, MCP 1.9k); frontend ≈13k LOC excl. CSS/lockfile | coverage manifest |
| Tests | backend ≈40.5k LOC (153 files); frontend 3.2k LOC (14 files) | manifest |
| Documentation/evidence | ≈30.5k lines docs + ≈77k lines prior reports/evidence (+447 untracked report artefacts) | manifest |
| Ruff lint/format | clean | executed |
| Pylint | 73 tracked diagnostics, 0 new (baseline gate PASS) | executed |
| mypy (gate) | 4 files clean | executed |
| mypy (whole `app`) | **316 errors / 85 files** (108 type-arg, 60 no-untyped-def, 43 arg-type, 25 attr-defined, 16 no-any-return, 12 call-overload) | executed |
| ESLint / tsc | clean; 0 `any`; 1 justified eslint-disable | executed / reviewer |
| Large units | 14 functions > 80 lines; 2 classes > 500 lines; `fact_assertion.py` 1,349 lines; `metric_contract.py` 1,299 | reviewer |
| Error handling | 9 broad `except`, all re-raise; typed domain exceptions (930-line `exceptions.py`) | reviewer |
| TODO/FIXME/`NotImplementedError` | 0 | reviewer |
| Dead/unused code | MCP gateway (no runtime caller), 7 unused audit actions, 8 BFF handlers not called by UI | reviewers |

## 2. Technical debt register (significant items)

Each item links to the issue register for root cause, fix, effort and acceptance criteria.

| Debt | Files (lines) | Impact | Severity | Fix / effort | Issue |
|---|---|---|---|---|---|
| Hand-rolled sentence splitting and lexicon-driven fact assertion | `app/llm/grounding.py:99-125`, `app/llm/fact_assertion.py` (1,349) | Core output corruption; extremely hard to reason about | P0 | Replace with structured claim spans + validated facts; 5 d | AUD-001 |
| God services | `patient_intake_service.py` (1,066), `workflow_orchestration_service.py` (963) | Change risk, low unit coverage (18 %/16 %) | P3 | Extract use-case classes; 5 d | AUD-046 |
| Evaluation package larger than the runtime it evaluates | `app/evaluation/**` (17.7k) | Maintenance cost; weak model gating | P2 | Replace with replay-based eval; 8 d | AUD-023 |
| Partial typing | 85 modules | Latent defects (e.g. `Result.rowcount` attr errors) | P2 | Ratchet strict mypy per package; 5 d | AUD-034 |
| Duplicated authorization rules | `patient_service.py:97-110` vs `patient_access.py:74-85` | Inconsistent PHI access | P2 | Single policy module; 1.5 d | AUD-024 |
| Test-only safety logic in production startup | `app/db/safety.py`, `app/db/startup.py` | Deployment coupling to a dev machine (port 5543) | P3 | Move to test harness; 1 d | AUD-047 |
| Hand-written frontend API types | `frontend/lib/types.ts` (754) | Silent contract drift | P2 | Generate from OpenAPI; 2 d | AUD-031 |
| Documentation sprawl | 60+ root reports, README phase history | Contradictory status claims; onboarding cost | P3 | Archive + single status doc; 2 d | AUD-035 |
| Scope creep / dead paths | billing module, MCP gateway, mock graph node | Maintenance without requirement value | P3 | ADR + remove/flag; 1 d | AUD-037 |
| Synchronous AI in request/transaction | orchestration service | Scalability and lock contention | P2 | Job queue, out-of-transaction generation; 4 d | AUD-026 |
| Single-host SQLite quota store on hot path | `app/core/traffic.py` | Halves throughput; no multi-host | P2 | Redis/Postgres store; part of T-07.3 | AUD-027 |

## 3. Standards assessment

* **PEP 8:** compliant (ruff). **PEP 257:** docstrings common in services/models but not enforced (Pylint C0114–C0116 disabled).
* **OOP/SOLID:** services and repositories are cohesive except the two god classes; protocols for LLM/RAG enable substitution (good DIP); grounding layer violates SRP.
* **DRY/KISS/YAGNI:** duplication in authorization and intake flows; the evaluation harness and multi-stage release-evidence machinery exceed what an academic MVP needs (YAGNI), while basic product gaps (citations, relevance threshold) remain.
* **Clean architecture:** domain logic is not framework-free (services depend on SQLAlchemy sessions and FastAPI exceptions), which is acceptable for a modular monolith of this size.

## 4. Recommendation

Do not rewrite. Incremental remediation is sufficient: fix AUD-001 by simplifying the grounding contract, extract the two god services, ratchet typing, generate frontend types, and archive historical documentation. Total for this report's items ≈ 30 person-days (included in 16).
