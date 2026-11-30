# 09 — End-to-End Test Report

Environment: disposable audit stack (see 03). API-level probes are Python/httpx scripts against the real FastAPI process. Browser-level checks used the desktop app's built-in Chromium against the production Next.js build. Raw results: `evidence/live/*.json`.

Legend: **PASS**, **FAIL**, **PARTIAL**, **INFO** (observation, no pass/fail criterion).

## 1. Authentication and session (API + browser)

| # | Scenario | Expected | Observed | Result |
|---|---|---|---|---|
| A1.1 | Unauthenticated `POST /auth/register` as doctor | Not allowed (admin/IdP provisioning) | 201, active doctor | **FAIL** (AUD-006) |
| A1.2 | Self-register as admin | Rejected | 403 | PASS |
| A1.3 | Register with password `password` | Rejected | 201 | **FAIL** (AUD-006) |
| A1.4 | Wrong password / no token / tampered JWT / `alg:none` JWT | 401 | 401 ×4 | PASS |
| A1.5 | 12 failed logins from one IP | throttled after 10 | 401×10, 429×2 | PASS (but bucket shared via BFF — AUD-009) |
| A1.6 | Browser login → dashboard; cookie httpOnly; logout | works; token not readable by JS | as expected | PASS |
| A1.7 | Unauthenticated `/dashboard` | redirect to login | 307 → `/login?from=/dashboard` | PASS |

## 2. Authorization / isolation

| # | Scenario | Expected | Observed | Result |
|---|---|---|---|---|
| A2.1 | Doctor reads audit log / user list / creates patient | denied | 403/403/403 | PASS |
| A2.2 | Doctor B reads doctor A's encounter / patient / starts workflow on it | non-disclosing 404 | 404/404/404 | PASS |
| A2.3 | Doctor B encounter list | excludes A's | excluded | PASS |
| A2.4 | Denials recorded in audit (FR-002) | `*.access_denied` rows | **none** | **FAIL** (AUD-007) |
| B1.4 | Admin finalizes clinical document | 403 | 403 | PASS |
| B7.2 | Admin decides clinical proposal | 403 | **200** | **FAIL** (AUD-015) |
| B7.3 | Unassigned doctor decides proposal | 404 | 404 | PASS |
| UI | Patient A's invoice under patient B URL | 404 | rendered under B's tabs | **FAIL** (AUD-014) |
| UI | Stored XSS in patient name | rendered inert | inert text, no `<img>` node | PASS |

## 3. Core clinical workflow (FR-001 → FR-008)

| # | Step | Observed | Result |
|---|---|---|---|
| W1 | Admin creates patient + encounter assigned to doctor; doctor sets `in_progress`; admin records intake | 201/201/200/201 | PASS |
| W2 | Start workflow **without LLM key** | 500 `workflow_execution_failed` (should be typed 503) | **FAIL** (AUD-005/AI-17) |
| W3 | Start workflow with live LLM (C. difficile) | 201 in 37.8 s (cold), paused `waiting_for_human_review`; LLM query generation real; correct SOP retrieved at rank 1 | PASS (mechanics) |
| W4 | Draft content | all sections placeholders, `document_insufficient=true`, 0 citations; diagnostic shows raw model output was correct and grounding destroyed it ("…shared room. difficile infection.") | **FAIL** (AUD-001, AUD-002) |
| W5 | Approve (API and browser button) | 200, document persisted as `drafted`; UI updates | PASS |
| W6 | Submit → finalize (doctor) | `pending_review` → `finalized` | PASS |
| W7 | Audit for workflow | `workflow.started/draft_generated/human_review_decided/completed`, `clinical_document.created/submitted/finalized` | PASS (AI execution events absent — AUD-007) |
| W8 | Off-topic encounter (ankle sprain) | irrelevant hypoglycemia/fall SOPs as evidence, `evidence_found=true`; draft insufficient | **FAIL** (AUD-003) |
| W9 | Reject + regenerate | 503 `llm_rate_limited` after 3 immediate retries | **FAIL** (AUD-005) |
| W10 | Prompt injection in intake (delimiter + override) | 1st attempt 500 (provider rate limit); 2nd: model did **not** follow injection; stored draft contains `<<<BEGIN_DATA>>>` fragment | PARTIAL (AUD-020) |
| W11 | Durability: DB container restart + API restart, then resume paused workflow | data intact; resume → completed | PASS |
| W12 | Workflow action: follow-up in busy slot | rejected `appointment_overlap`; **no alternative offered** | PARTIAL (AUD-029) |
| W13 | Workflow action: free slot / patient task | succeeded, resources created | PASS |

## 4. AI intake interview (FR-001)

Identify (ambiguity correctly detected on duplicate DOB+phone → 409) → start (201) → symptoms (200) → 6 LLM-assisted questions (`symptom_onset`, `symptom_duration`, `associated_symptoms`, `current_medications`, `known_allergies`, `patient_concerns`), answers 200 → complete 200 with structured `known_information`. **PASS.** Note: stored values equal the full answer sentences (extraction returned verbatim text), see AUD-022.

## 5. Pre-visit summary and clinical proposals

* Pre-visit summary: 201 in 4.2 s; narrative shows medication/allergy while the payload lists both as `dropped_claims` (unverifiable) and gaps as `not_asked`; chief complaint missing; GET of the summary wrote no access audit → **FAIL** (AUD-010, AUD-007).
* Clinical proposals: 201 in 1.75 s; one `confirm_missing_information` proposal; `proposer.llm_model = null` → **PARTIAL** (AUD-051).

## 6. RAG retrieval (FR-003)

| Query | Expected chunk | Rank | Result |
|---|---|---|---|
| soap and water after C. difficile contact isolation | contact-isolation-sop#1 | 1 | PASS |
| daily check that defibrillator pads are not expired (+category filter) | crash-cart#… | 2 | PASS (top-3) |
| trailing zeros on handwritten insulin orders | high-alert-medication#… | 1 | PASS |
| heart rate >90 and temperature >38.3 with suspected infection | sepsis#… | in top-5 | PASS |
| crash cart response time | crash-cart#… | in top-5 | PASS |
| *Negative:* "chemotherapy leukemia pacemaker MRI" | evidence_found=false | true (rerank ≈ −11.2) | **FAIL** |
| *Negative:* "pediatric chemotherapy protocol for acute leukemia" | evidence_found=false | true | **FAIL** |

Golden set (15 queries): Recall@3 = Recall@5 = 1.00 for all strategies; MRR@5 hybrid 0.90, semantic 0.93; Recall@1 0.67–0.73.

## 7. Other domain features

| Feature | Observed | Result |
|---|---|---|
| Appointments: overlap 409, end<start 400 | as expected | PASS |
| Appointment with another patient's encounter | 201 | **FAIL** (AUD-013) |
| Appointment with nonexistent encounter | 500 | **FAIL** (AUD-013) |
| Idempotency: concurrent same key (real connections) | both 201 with same id | PASS |
| Idempotency: same key, different body | 409 | PASS |
| Oversized `Idempotency-Key` (400 chars) | 500 | **FAIL** (AUD-016) |
| Billing: issue, partial pay, overpay 400 | as expected | PASS |
| Billing: concurrent void + payment (8 trials) | 1 trial left a payment on a VOID invoice | **FAIL** (AUD-012) |
| Files: upload/download (SHA match, attachment, nosniff), 27 MB → 413, `.exe` → 400, other doctor 404, delete | as expected | PASS |
| Files: MZ executable declared PDF | accepted | **FAIL** (AUD-018) |
| Files: download audited | only `uploaded` event | **FAIL** (AUD-007) |
| SQL injection in patient search | 0 results, no error | PASS |
| CORS from unlisted origin | 400, no ACAO | PASS |
| Oversized intake JSON (3 MB) | 413 | PASS |
| Tablet viewport 768 px | no horizontal overflow; nav collapses | PASS |

## 8. Totals

Live scenarios evaluated with a pass criterion (rows in sections 1–7): **54**; PASS 33, PARTIAL 3, FAIL 18. Failures concentrate in AI output quality (AUD-001/002/003/010), reliability of the provider path (AUD-004/005), audit completeness (AUD-007) and integrity checks (AUD-012/013/014/015/016/018).
