# R6 — Synthetic E2E Workflow Report

**Date:** 2026-11-17 · **Status:** PASS (with disclosed Fake LLM) · **Live LLM calls:** none

## 1. Outcome

The full synthetic path ran against the Stage 2 disposable database (`127.0.0.1:5561`) and the API on `:8000` with `APP_ENV=test` (FakeLlmClient). Browser login as Doctor A succeeded; the encounter page shows workflow **completed** and the clinical document page shows **finalized**. Protected 5543 catalog MD5 stayed `15f767d049a7af34ea3f2bb042df3b9f` with inserted/updated/deleted = 0.

## 2. Environment

| Item | Value |
|---|---|
| API | `http://127.0.0.1:8000`, `APP_ENV=test`, `LLM_API_KEY=""` → FakeLlmClient |
| Frontend | `http://127.0.0.1:3000`, `BACKEND_API_URL=http://127.0.0.1:8000` |
| Database | `mediflow-stage2-e2e-20261117` / sysid `7709041482792194082` |
| Users | Synthetic admin + Doctor A/B in git-ignored `.stage2-users.env` |
| LLM disclosure | Fake default draft only. Grounding correctly marks sections insufficient. Not clinical sign-off. |

## 3. PASS / FAIL / BLOCKED matrix

| Step | API | Browser | Status | Evidence |
|---|---|---|---|---|
| Login | 200 | Dashboard as Doctor A | PASS | `r6-api-e2e.json`; `r6-01-dashboard.png` / `r6-01-after-login.png` |
| Patient | 201 | Patient created UI | PASS | API id in JSON; `r6-02-patient-created.png` |
| Encounter | 201 scheduled | Encounter page | PASS | `r6-03-encounter-created.png` |
| Intake | 201 (admin-only create) | Intake recorded | PASS | `r6-04-intake-recorded.png` |
| Workflow start | 201 → `waiting_for_human_review` | Draft awaiting review | PASS | Fake LLM + warm RAG; `r6-05-draft-awaiting-review.png` |
| Review / Draft | draft present, `document_insufficient=true` | Review UI | PASS | Expected under Fake defaults |
| Approve | 200 → `completed`, clinical_document_id set | Workflow completed | PASS | `r6-06-approved-completed.png` |
| Submit | 200 → `pending_review` (body `{version}`) | pending_review UI | PASS | `r6-07-pending-review.png` |
| Finalize | 200 → `finalized` | Document terminal | PASS | `r6-08-finalized.png`, `r6-03-finalized-document.png`; DB `status=finalized` |
| Bad credentials | — | Login rejected | PASS | `r6-09-bad-credentials.png` |

## 4. Latest API run (IDs)

From `audit/2026-11-17/stage2/r6-api-e2e.json` (latest):

| Resource | ID |
|---|---|
| patient | `08bc…` run: see JSON `ids.patient_id` |
| encounter | `08bcab2c-2e57-4a6b-a81a-f526e31915ad` |
| intake | see JSON |
| workflow | see JSON |
| clinical document | `a55c2ddf-936d-487c-98fd-d5124cb2cc96` → **finalized** |

HTTP sequence: login 200 → patient 201 → encounter 201 → intake 201 → doctor login 200 → workflow 201 → approve 200 → get document 200 → submit 200 → finalize 200.

## 5. Notes

- First workflow after process start can take ~64 s (embedding/reranker cold start). Client timeout must be ≥180 s; subsequent runs ~20 s.
- Workflow UI message still says “drafted — finalize from document page” after approve; actual document status after submit/finalize is `finalized` (verified in UI and DB).
- Fake draft content is intentionally insufficient; clinician finalize still succeeds as a state transition (authorized workflow), which matches the product rule that finalize is a human action, not an LLM gate.
- Next.js hydration overlay appeared once on the encounter page during automation; navigation to the document URL still worked.

## 6. Stage 1 R2 closure

Authenticated browser login and logged-in dashboard/encounter/document views were executed successfully against Next 16.4.6. That closes the Stage 1 residual authenticated-browser gap for scoring purposes (see Stage 2 executive summary when written).
