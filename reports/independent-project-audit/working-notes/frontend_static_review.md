# MediFlow frontend: independent static review

- Scope: `frontend/` (Next.js 16.4.6 App Router, React 19.2.8, TypeScript, Vitest), compared against `backend/app/api/v1/**` and `backend/app/schemas/**`.
- Method: read-only static reading. Nothing was built, run or tested; no network calls; `.env.local` and secrets were not opened.
- Reviewed revision: branch `claude/presentation-walkthrough-fixes`, HEAD `616edc4`. **The "uncommitted" changes named in the brief were committed while this review ran.** They are now in `5f10934` (visit picker + GET `/api/encounters`), `5c8935c` (login redesign), `6244887` (invoice line paging) and `616edc4` (SonarCloud fixes, committed 17:42 +0530). The frontend `git status` was clean when files were read. Section 5 covers them.
- Evidence labels: **C** = confirmed by reading the code; **S** = suspected (depends on runtime, deployment or framework behaviour that was not executed).
- Prior agent-written docs (`docs/project-report/07_FRONTEND_ARCHITECTURE.md`, README) were treated as claims. Its auth description (httpOnly, SameSite=Lax, Secure only in production, fixed 30-minute max age) matches the code.

---

## 1. File inventory

Status key:
- OK: no issue found.
- FE-xx: has a finding.
- DEAD: not referenced by any UI.
- NEW: changed in the commits covered by section 5.

### 1a. Config, build and root

| Path | Purpose | LOC | Status |
|---|---|---:|---|
| `proxy.ts` | Next 16 route guard; cookie-presence check for `/dashboard/:path*` | 39 | OK (UX-only gate, documented as such) |
| `next.config.mjs` | standalone output, turbopack root, `allowedDevOrigins` | 21 | FE-07 (no security headers) |
| `eslint.config.mjs` | next core-web-vitals + typescript presets | 12 | OK |
| `tsconfig.json` | strict TS, `@/*` alias | 41 | OK |
| `vitest.config.ts` | jsdom unit tests; excludes PG integration test | 29 | OK |
| `vitest.connected.config.ts` | node env, PG integration test only | 14 | OK |
| `Dockerfile` | multi-stage, pinned digests, distroless non-root, healthcheck `/login` | 35 | OK (`.dockerignore` excludes `.env*`) |
| `package.json` | deps; scripts dev/build/lint/test/type-check | 35 | FE-20 (unused devDeps; stale "Phase 1" description) |
| `app/layout.tsx` | root html/body, metadata | 16 | OK |
| `app/page.tsx` | landing; redirects signed-in users to `/dashboard` | 26 | FE-20 (stale "Phase 1 foundation" copy) |
| `app/error.tsx` | root error boundary (generic message) | 12 | FE-18 (the only boundary; no dashboard-level error/loading UI) |
| `app/globals.css` | design tokens, primitives, plus a "legacy layer" | 1496 | FE-20 (two styling vocabularies) |
| `app/login/page.tsx` | sign-in form (client) | 139 | NEW; FE-16 (a11y nits) |
| `app/login/login.module.css` | login page styling | 112 | NEW; OK |

### 1b. lib/

| Path | Purpose | LOC | Status |
|---|---|---:|---|
| `lib/api-proxy.ts` | BFF transport: `proxyMutation`, `proxyQuery`, `proxyUpload`, `proxyBinaryGet` | 107 | FE-03, FE-09, FE-11 |
| `lib/protected-proxy.ts` | alias of `proxyQuery` for ping routes | 5 | DEAD (only used by unused ping routes) |
| `lib/backend.ts` | `backendFetch` with per-class deadlines; strict error-envelope check | 44 | OK |
| `lib/api.ts` | server-side `apiGet` for Server Components | 85 | OK |
| `lib/session.ts` | `getSessionToken`; `getCurrentUser` via `/users/me` | 65 | FE-19 (not request-cached; about 2 calls per navigation) |
| `lib/constants.ts` | cookie name, protected prefixes | 9 | OK |
| `lib/request-transport.ts` | `boundedFetch`: deadline covers body; stream lifecycle | 90 | OK |
| `lib/transport-errors.ts` | sanitized transport error envelope | 38 | OK |
| `lib/client-transport.ts` | browser `clientFetch` with `NEXT_PUBLIC_*` timeouts | 14 | OK |
| `lib/idempotency-key.ts` | UUID/random key generator | 25 | OK |
| `lib/idempotent-submission.ts` | `IdempotentSubmitter` key-retention state machine | 272 | OK (well specified) |
| `lib/use-json-mutation.ts` | JSON mutation hook | 60 | FE-05 (error is state; callers read it stale) |
| `lib/use-upload-mutation.ts` | multipart upload hook; SHA-256 identity | 56 | FE-11 (whole-file hash in memory) |
| `lib/format.ts` | dates, file size, re-exports money | 49 | FE-08 (locale/TZ-dependent `toLocale*`) |
| `lib/money.ts` + `lib/billing-policy.json` | integer minor-unit parsing/formatting (BigInt) | 74 + 7 | OK (parity with backend `billing_policy.py`) |
| `lib/cx.ts` | className join | 8 | OK |
| `lib/intake-steps.ts` | status to step mapping | 42 | OK |
| `lib/patient-names.ts` | resolves patient names one GET per id | 27 | FE-19 (N+1) |
| `lib/pre-visit.ts` | pre-visit labels, date formatters | 139 | FE-20 (duplicate formatters; `COPILOT_SECTIONS` unused) |
| `lib/proposals.ts` | proposal labels; client mirror of advisory-language guard | 86 | FE-20 (`isDecided` unused) |
| `lib/types.ts` | hand-written mirrors of backend schemas | 754 | FE-21 (not generated; some exports unused) |

### 1c. components/

| Path | Purpose | LOC | Status |
|---|---|---:|---|
| `components/layout/nav.ts` | role-filtered nav model | 94 | OK |
| `components/layout/Sidebar.tsx` | desktop rail + `MobileNav` | 79 | OK |
| `components/layout/TopBar.tsx` | user name/role, logout | 25 | OK |
| `components/layout/LogoutButton.tsx` | POST `/api/auth/logout` | 32 | FE-17 |
| `components/layout/PageHeader.tsx` | page title/actions | 26 | OK |
| `components/ErrorBanner.tsx` | `role="alert"` error text | 8 | OK |
| `components/PaginationControls.tsx` | prev/next links | 60 | OK |
| `components/PatientSectionNav.tsx` | patient record tabs | 43 | OK |
| `components/patient/PatientContextHeader.tsx` | patient identity strip (overview page only) | 36 | FE-06 (not used on sub-pages) |
| `components/ui/Button.tsx` | button primitive | 51 | OK |
| `components/ui/DataTable.tsx` | table primitive (focusable labelled region) | 72 | OK |
| `components/ui/EmptyState.tsx` | empty-state primitive | 23 | OK |
| `components/ui/StatusBadge.tsx` | status to tone/label (text, not colour only) | 106 | OK |
| `components/PatientForm.tsx` | create/edit patient; reused for intake demographics | 125 | FE-14 (intake re-entry) |
| `components/EncounterForm.tsx` | create encounter | 79 | FE-10 |
| `components/EncounterStatusActions.tsx` | start/complete/cancel | 68 | FE-15 |
| `components/AppointmentForm.tsx` | create appointment | 100 | FE-10 |
| `components/AppointmentStatusActions.tsx` | complete/cancel | 57 | FE-15 |
| `components/IntakeForm.tsx` | manual encounter intake record | 94 | OK |
| `components/IntakeStartForm.tsx` | start interview (reason + identify) | 75 | FE-14 |
| `components/PatientIdentityPanel.tsx` | identity match (matched/new/ambiguous) | 236 | OK |
| `components/PatientIntakeWorkflow.tsx` | interview driver, history, transfer picker | 404 | NEW; FE-12, FE-20 |
| `components/SymptomIntakeForm.tsx` | symptoms step | 175 | OK |
| `components/ProgressiveQuestion.tsx` | one question at a time | 176 | FE-04 |
| `components/PatientHistoryPanel.tsx` | returning-patient history | 92 | OK |
| `components/NewClinicalDocumentForm.tsx` | manual document creation | 68 | OK |
| `components/ClinicalDocumentWorkspace.tsx` | edit/submit/finalize/reject/reopen | 216 | FE-08, FE-15 |
| `components/InvoiceCreateForm.tsx` | draft invoice | 208 | OK |
| `components/InvoiceStatusActions.tsx` | issue/void | 59 | FE-20 (no void for drafts) |
| `components/RecordPaymentForm.tsx` | payment | 104 | OK |
| `components/MedicationRecordForm.tsx` | add/correct medication | 173 | OK |
| `components/CounsellingSessionForm.tsx` | record counselling session | 234 | FE-08 (UTC default time) |
| `components/PatientFileUploadForm.tsx` | upload | 93 | FE-11, FE-20 |
| `components/PatientFileDeleteButton.tsx` | two-step delete | 49 | OK |
| `components/pre-visit/PreVisitCopilot.tsx` | generate/view pre-visit summaries | 237 | FE-05 |
| `components/pre-visit/SummaryNarrative.tsx` | AI layer with verdicts | 141 | OK |
| `components/pre-visit/ClinicalContext.tsx` | record layer (gaps/conflicts/facts) | 158 | OK |
| `components/proposals/ClinicalProposals.tsx` | generate/decide proposals | 276 | FE-13 (generic error) |
| `components/proposals/ProposalCard.tsx` | one proposal | 218 | OK |
| `components/proposals/DecisionDialog.tsx` | accept/modify/reject dialog | 143 | FE-16 |
| `components/proposals/DecisionHistory.tsx` | decision list | 54 | OK |
| `components/proposals/ProposalDecisionControls.tsx` | three buttons | 44 | OK |
| `components/workflow/WorkflowSection.tsx` | AI documentation workflow (server) | 327 | FE-18 (no polling; "reload the page") |
| `components/workflow/WorkflowStartButton.tsx` | start workflow | 65 | OK |
| `components/workflow/WorkflowReviewActions.tsx` | approve/reject/regenerate | 202 | OK |
| `components/workflow/WorkflowActionPanel.tsx` | post-approval patient task | 137 | FE-20 (prefilled "Synthetic follow-up task"; undefined CSS classes) |

### 1d. app/dashboard/ pages

All pages are Server Components. The routes are listed in section 2.

| Path | Purpose | LOC | Status |
|---|---|---:|---|
| `dashboard/layout.tsx` | shell; `getCurrentUser`; redirect when signed out | 33 | OK |
| `dashboard/page.tsx` | home queues + stats | 241 | FE-06 |
| `dashboard/patients/page.tsx` | directory/search (admin) | 137 | OK |
| `dashboard/patients/new/page.tsx` | | 17 | FE-16 (nested `<main>`) |
| `dashboard/patients/[patientId]/page.tsx` | | 133 | OK |
| `dashboard/patients/[patientId]/edit/page.tsx` | | 33 | FE-16 |
| `dashboard/patients/[patientId]/medications/page.tsx` | | 119 | FE-16 |
| `dashboard/patients/[patientId]/medications/new/page.tsx` | | 46 | FE-16 |
| `dashboard/patients/[patientId]/medications/[recordId]/page.tsx` | | 97 | FE-02 |
| `dashboard/patients/[patientId]/files/page.tsx` | | 122 | FE-16 |
| `dashboard/patients/[patientId]/billing/page.tsx` | | 120 | FE-16 |
| `dashboard/patients/[patientId]/billing/new/page.tsx` | | 45 | FE-16 |
| `dashboard/patients/[patientId]/billing/[invoiceId]/page.tsx` | | 193 | NEW; FE-02 |
| `dashboard/patients/[patientId]/counselling/page.tsx` | | 117 | FE-16 |
| `dashboard/patients/[patientId]/counselling/new/page.tsx` | | 59 | OK |
| `dashboard/patients/[patientId]/counselling/[sessionId]/page.tsx` | | 86 | FE-02 |
| `dashboard/encounters/page.tsx` | | 148 | FE-19 |
| `dashboard/encounters/new/page.tsx` | | 44 | FE-10 |
| `dashboard/encounters/[encounterId]/page.tsx` | | 263 | FE-06, FE-19 |
| `dashboard/encounters/[encounterId]/documents/new/page.tsx` | | 27 | FE-16 |
| `dashboard/encounters/[encounterId]/intake/new/page.tsx` | | 27 | FE-16 |
| `dashboard/encounters/[encounterId]/intake/[intakeId]/edit/page.tsx` | | 30 | FE-16 |
| `dashboard/documents/page.tsx` | | 167 | FE-19 |
| `dashboard/documents/[documentId]/page.tsx` | | 91 | OK |
| `dashboard/appointments/page.tsx` | | 91 | FE-08 |
| `dashboard/appointments/new/page.tsx` | | 28 | FE-10 |
| `dashboard/appointments/[appointmentId]/page.tsx` | | 90 | FE-08 |
| `dashboard/intake/page.tsx` | | 21 | FE-20 (no role gate) |
| `dashboard/intake/[sessionId]/page.tsx` | | 44 | NEW; OK |
| `dashboard/audit/page.tsx` | | 99 | FE-16, FE-20 |

### 1e. app/api/ route handlers

49 handlers, 7–62 LOC each; details in section 3.

| Status | Handlers |
|---|---|
| OK (thin pass-through) | All except those below |
| DEAD (no caller in `app/` or `components/`) | `protected/admin` GET, `protected/doctor` GET, `counselling-sessions/[sessionId]` PATCH, `clinical-proposals` GET, `clinical-proposals/[proposalId]/decisions` GET, `pre-visit-summaries` GET, `pre-visit-summaries/[summaryId]` GET, `workflows/[workflowId]/actions` GET |
| NEW | `encounters/route.ts` GET (commit `5f10934`) |
| FE-01 | `auth/login` |

### 1f. tests/

| Path | Purpose | LOC | Status |
|---|---|---:|---|
| `tests/idempotent-submission.test.tsx` | submitter key-retention policy, uploads, limits | 687 | OK (strong) |
| `tests/direct-fetch-idempotency.test.tsx` | proposal decision / workflow start / review key reuse | 655 | OK (strong) |
| `tests/clinical-proposals.test.tsx` | proposal rendering, dialog, failures, storage hygiene | 369 | OK |
| `tests/pre-visit-copilot.test.tsx` | copilot states, provenance, failure | 307 | FE-05 (asserts the misleading message) |
| `tests/transport-consumers.test.ts` | `getCurrentUser`/`apiGet`/proxies against mocked backend | 213 | OK |
| `tests/invoice-create-form.test.tsx` | money conversion, invalid inputs | 175 | OK |
| `tests/counselling-session-form.test.tsx` | follow-up rule, defaults | 162 | OK (does not check the timestamp default) |
| `tests/transport.test.ts` | bounded fetch deadlines/stream cancel | 133 | OK |
| `tests/medication-record-form.test.tsx` | payload shape | 132 | OK |
| `tests/format.test.ts` | money/file size | 89 | OK |
| `tests/intake-visit-picker.test.tsx` | visit picker (4 cases) | 80 | NEW; OK |
| `tests/transport-postgres.integration.test.ts` | lost-response replay against real PG (harness-only) | 58 | OK |
| `tests/login-transport.test.tsx` | login error handling, error boundary | 55 | OK |
| `tests/quota-proxy.test.ts` | 429 `Retry-After` relayed by every proxy kind | 41 | OK |

There are 14 Vitest unit files plus 1 harness-only integration file, 15 in total. The brief expected "about 20".

---

## 2. Route map

Notes that apply to every row:
- `/users/me`: `dashboard/layout.tsx` calls `GET /api/v1/users/me` on every dashboard page, and almost every page calls it again through `getCurrentUser()`.
- "srv" means a server-side `apiGet` straight to FastAPI with the Bearer token from the cookie.
- "BFF" means a browser call to a Next route handler.
- Backend paths are under `/api/v1`.
- Every `limit` used is at or below the backend `MAX_LIMIT = 100` (`backend/app/schemas/pagination.py:16`).

| Page URL | Page file | Data calls (BFF → backend) | Roles (UI gate) | Notes |
|---|---|---|---|---|
| `/` | `app/page.tsx` | srv `GET /users/me` only if a cookie exists | public | Signed-in users are redirected to `/dashboard`. |
| `/login` | `app/login/page.tsx` | BFF `POST /api/auth/login` → `POST /auth/login` (form `username`/`password`) | public | Always pushes `/dashboard`. Ignores the `from` query param that `proxy.ts:30` sets, so there is no open redirect but also no return-to. |
| `/dashboard` | `dashboard/page.tsx` | srv `GET /encounters?status_filter=in_progress&limit=6`, `GET /encounters?status_filter=scheduled&limit=6`, `GET /appointments?limit=6`. Admin only: `GET /patients?limit=1`, `GET /audit-events?limit=8`. Then `GET /patients/{id}` once per unique patient. | admin, doctor | Counts come from real backend `total`s; there is no mock data. Errors render as "—" or an empty state (FE-06). |
| `/dashboard/patients` | `patients/page.tsx` | srv `GET /patients?search&limit=20&offset` | admin (doctor gets a static notice) | Backend `list_patients` requires admin; the UI matches. |
| `/dashboard/patients/new` | `patients/new/page.tsx` | BFF `POST /api/patients` → `POST /patients` | admin (redirect) | |
| `/dashboard/patients/[patientId]` | `patients/[patientId]/page.tsx` | srv `GET /patients/{id}`, `GET /encounters?patient_id&limit=50` | any (backend scopes) | No pagination after 50 encounters. |
| `/dashboard/patients/[patientId]/edit` | `.../edit/page.tsx` | srv `GET /patients/{id}`; BFF `PATCH /api/patients/{id}` → `PATCH /patients/{id}` | admin | A non-404 failure silently redirects to the list. |
| `/dashboard/patients/[patientId]/medications` | `.../medications/page.tsx` | srv `GET /patients/{id}`, `GET /medication-records?patient_id&medication_status&limit=20&offset` | any | |
| `/dashboard/patients/[patientId]/medications/new` | `.../medications/new/page.tsx` | BFF `POST /api/medication-records` → `POST /medication-records` | any | |
| `/dashboard/patients/[patientId]/medications/[recordId]` | `.../medications/[recordId]/page.tsx` | srv `GET /patients/{id}`, `GET /medication-records/{rid}`; BFF `PATCH /api/medication-records/{rid}` | any | Does not check `record.patient_id === patientId` (FE-02). |
| `/dashboard/patients/[patientId]/files` | `.../files/page.tsx` | srv `GET /patients/{id}`, `GET /patients/{id}/files?category&limit=20&offset`. BFF `POST /api/patients/{id}/files` (multipart). Download link `GET /api/patient-files/{fid}/content`. BFF `DELETE /api/patient-files/{fid}`. | any; delete button admin only | Backend delete requires admin. |
| `/dashboard/patients/[patientId]/billing` | `.../billing/page.tsx` | srv `GET /patients/{id}`, `GET /invoices?patient_id&invoice_status&limit=20&offset` | any; "New invoice" admin only | |
| `/dashboard/patients/[patientId]/billing/new` | `.../billing/new/page.tsx` | BFF `POST /api/invoices` → `POST /invoices` | admin | |
| `/dashboard/patients/[patientId]/billing/[invoiceId]` | `.../billing/[invoiceId]/page.tsx` | srv `GET /patients/{id}`, `GET /invoices/{iid}`, `GET /invoices/{iid}/lines?limit=100` (plus `offset=100` when total > 100), `GET /invoices/{iid}/payments?limit=100`. BFF `POST /api/invoices/{iid}/issue`, `/void`, `/payments`. | any; actions admin only | Lines paging was fixed in `6244887`. Payments are capped at 100 with no paging. No check that the invoice belongs to the patient in the URL (FE-02). |
| `/dashboard/patients/[patientId]/counselling` | `.../counselling/page.tsx` | srv `GET /patients/{id}`, `GET /counselling-sessions?patient_id&category&limit=20&offset` | any | |
| `/dashboard/patients/[patientId]/counselling/new` | `.../counselling/new/page.tsx` | srv `GET /patients/{id}`, `GET /users?limit=100` (admin-only; a doctor gets 403 and falls back to self). BFF `POST /api/counselling-sessions`. | any | |
| `/dashboard/patients/[patientId]/counselling/[sessionId]` | `.../counselling/[sessionId]/page.tsx` | srv `GET /patients/{id}`, `GET /counselling-sessions/{sid}` | any | No ownership check (FE-02). No edit UI, although a PATCH BFF exists. |
| `/dashboard/encounters` | `encounters/page.tsx` | srv `GET /encounters?status_filter&limit=20&offset`, then N× `GET /patients/{id}` | any | |
| `/dashboard/encounters/new` | `encounters/new/page.tsx` | srv `GET /patients?limit=100`, `GET /users?role=doctor&limit=100`; BFF `POST /api/encounters` | admin | Dropdowns are capped at 100 (FE-10). |
| `/dashboard/encounters/[encounterId]` | `encounters/[encounterId]/page.tsx` + `WorkflowSection` | srv calls are listed after this table. Browser calls: `PATCH /api/encounters/{id}/status`, `POST /api/workflows`, `POST /api/workflows/{wid}/resume`, `POST /api/workflows/{wid}/actions`, `POST /api/pre-visit-summaries`, `POST /api/clinical-proposals`, `POST /api/clinical-proposals/{pid}/decision`, `GET /api/clinical-proposals/{pid}` | any (backend scopes doctors to assigned encounters) | Up to about 30 backend reads (including two `/users/me` calls) before the first byte; no streaming (FE-19). 5xx on summaries/proposals is shown as empty (FE-06). |
| `/dashboard/encounters/[id]/documents/new` | `.../documents/new/page.tsx` | BFF `POST /api/encounters/{id}/clinical-documents` | doctor (redirect) | Backend `require_doctor`. |
| `/dashboard/encounters/[id]/intake/new` | `.../intake/new/page.tsx` | BFF `POST /api/encounters/{id}/intake-records` | admin | Backend `require_admin`. |
| `/dashboard/encounters/[id]/intake/[intakeId]/edit` | `.../intake/[intakeId]/edit/page.tsx` | srv `GET /encounters/{id}/intake-records/{iid}`; BFF `PATCH /api/encounters/{id}/intake-records/{iid}` | admin | |
| `/dashboard/documents` | `documents/page.tsx` | srv `GET /clinical-documents?status_filter&limit=20&offset`, then N× `GET /encounters/{id}` and N× `GET /patients/{id}` | any | Defaults to the `pending_review` tab. |
| `/dashboard/documents/[documentId]` | `documents/[documentId]/page.tsx` | srv `GET /clinical-documents/{id}`, `GET /encounters/{eid}`, `GET /patients/{pid}`. BFF `PATCH /api/clinical-documents/{id}`, `POST .../submit`, `/finalize`, `/reject`, `/reopen`. | actions only for the assigned doctor (`canAct`) | Matches backend `require_doctor` plus scoped encounter. The author and the "reviewer" are the same doctor (self-finalize); that rule is the backend's. |
| `/dashboard/appointments` | `appointments/page.tsx` | srv `GET /appointments?limit=20&offset` | any; "New appointment" admin only | No patient column. Times are formatted on the server (FE-08). |
| `/dashboard/appointments/new` | `appointments/new/page.tsx` | srv `GET /patients?limit=100`, `GET /users?role=doctor&limit=100`; BFF `POST /api/appointments` | admin | List errors are not shown (FE-06/FE-10). |
| `/dashboard/appointments/[appointmentId]` | `appointments/[appointmentId]/page.tsx` | srv `GET /appointments/{id}`, `GET /patients/{pid}`, admin `GET /users?role=doctor&limit=100`; BFF `PATCH /api/appointments/{id}/status` | any; actions admin only | Backend status update requires admin. |
| `/dashboard/intake` | `intake/page.tsx` | BFF `POST /api/patient-intake/identify` → `POST /patient-intake/identify`; BFF `POST /api/patient-intake` → `POST /patient-intake` | nav: admin only; **the page itself has no gate** | Both backend endpoints require admin, so a doctor who types the URL can fill the form and then gets a 403. |
| `/dashboard/intake/[sessionId]` | `intake/[sessionId]/page.tsx` + `PatientIntakeWorkflow` | srv `GET /patient-intake/{sid}`. Browser: `GET /api/patient-intake/{sid}`, `POST .../demographics` (admin), `/symptoms`, `/next-question`, `/answers`, `/decline`, `/complete`, `/abandon`, `GET .../history`, `GET /api/encounters?patient_id&limit=100&offset` (NEW), `POST .../transfer-to-encounter` (admin) | any; attach admin only (`canAttachVisit`) | |
| `/dashboard/audit` | `audit/page.tsx` | srv `GET /audit-events?entity_type&limit=30&offset` | admin (redirect) | The filter offers 5 of the 16 entity types the backend records (FE-20). |

Server-side reads on `/dashboard/encounters/[encounterId]`:
- `GET /encounters/{id}`
- `GET /patients/{pid}`
- `GET /encounters/{id}/intake-records?limit=50`
- `GET /encounters/{id}/clinical-documents?limit=50`
- `GET /pre-visit-summaries?patient_id&limit=10`
- `GET /clinical-proposals?patient_id&encounter_id&limit=20`
- `GET /clinical-proposals/{pid}/decisions?limit=20`, once for each of up to 20 proposals
- `GET /encounters/{id}/workflow` (404 means no workflow yet)
- `GET /workflows/{wid}/revisions?limit=20`

Backend endpoints that no UI uses:
- `GET /patient-tasks`, `GET /patient-tasks/{id}`. A task created from the workflow panel is never viewable afterwards.
- `GET /communication-drafts`, `GET /communication-drafts/{id}`.
- `GET /workflows/{id}`.
- `GET /knowledge/health`, `POST /knowledge/retrieve`.
- `POST /auth/register`. It is public and doctor-only; this is a backend item, noted for cross-reference.
- Appointment `doctor_id`/`patient_id` filters and audit `actor_id`/`occurred_*` filters.
- Two of the three workflow action types (`create_follow_up_appointment`, `generate_communication_draft`).

---

## 3. BFF route handlers

Common behaviour of all `proxyMutation`, `proxyUpload` and `proxyQuery` handlers:
- They read the `mediflow_access_token` cookie and return 401 with no backend call when it is missing.
- They forward `Authorization: Bearer`.
- Mutations relay `Idempotency-Key` and always send `Content-Type: application/json` with the raw body.
- **None checks `Origin`, `Referer` or a CSRF token** (FE-03).
- Backend error bodies are passed through only when they have exactly `{error_code, message, correlation_id, details}` (`lib/backend.ts:25-43`); anything else becomes a sanitized 502.
- Path segments are inserted without `encodeURIComponent` or UUID validation (FE-20, S).

| Handler (methods) | Backend target | Auth / CSRF | Contract match |
|---|---|---|---|
| `auth/login` POST | `POST /auth/login` (form) | public; sets httpOnly, SameSite=Lax cookie, `secure` only when `NODE_ENV=production`, maxAge fixed at 1800 s; **no client IP forwarded** | Y (username = email). FE-01. |
| `auth/logout` POST | none | deletes the cookie; no server revocation, no Origin check | n/a (FE-17) |
| `appointments` POST | `POST /appointments` (admin) | common | Y: patient_id, doctor_id, scheduled_start/end ISO, reason |
| `appointments/[id]/status` PATCH | `PATCH /appointments/{id}/status` (admin) | common | Y `{status}` |
| `clinical-documents/[id]` PATCH | `PATCH /clinical-documents/{id}` (doctor) | common | Y `{content, version}` |
| `clinical-documents/[id]/submit`, `/finalize`, `/reopen` POST | matching backend POST (doctor) | common | Y `{version}` |
| `clinical-documents/[id]/reject` POST | `POST .../reject` | common | Y `{version, reason}` |
| `clinical-proposals` POST, GET | `POST`/`GET /clinical-proposals` | common | POST Y `{patient_id, encounter_id}`. GET (DEAD) forwards `patient_id, encounter_id, status, limit, offset`; backend aliases `status`, so Y. |
| `clinical-proposals/[id]` GET | `GET /clinical-proposals/{id}` | common | Y |
| `clinical-proposals/[id]/decision` POST | `POST .../decision` | common | Y `{decision, expected_version, decision_reason, modification}` |
| `clinical-proposals/[id]/decisions` GET | `GET .../decisions` | common | Y; does not forward limit/offset (backend default 20). DEAD. |
| `counselling-sessions` POST | `POST /counselling-sessions` | common | Y (all `CounsellingSessionCreate` fields) |
| `counselling-sessions/[id]` PATCH | `PATCH /counselling-sessions/{id}` | common | Y, DEAD |
| `encounters` GET (NEW), POST | `GET`/`POST /encounters` | common | GET forwards only `patient_id, limit, offset` (allowlist). POST Y `{patient_id, assigned_doctor_id, reason}`. |
| `encounters/[id]/status` PATCH | `PATCH /encounters/{id}/status` | common | Y |
| `encounters/[id]/clinical-documents` POST | `POST /encounters/{id}/clinical-documents` (doctor) | common | Y `{document_type, content}` |
| `encounters/[id]/intake-records` POST; `/[intakeId]` PATCH | matching (admin) | common | Y `{structured_fields}` |
| `invoices` POST | `POST /invoices` (admin) | common | Y: patient_id, currency, due_date, tax_minor, notes, lines[] (`unit_price_minor` int) |
| `invoices/[id]/issue`, `/void` POST | matching (admin; no body) | common | Y (the `{}` body is ignored) |
| `invoices/[id]/payments` POST | `POST /invoices/{id}/payments` | common | Y `{amount_minor, method, reference}` |
| `medication-records` POST; `/[id]` PATCH | matching | common | Y |
| `patient-files/[id]` DELETE | `DELETE /patient-files/{id}` (admin) | common | Y (backend returns 200 + JSON, so the JSON proxy works) |
| `patient-files/[id]/content` GET | `GET /patient-files/{id}/content` | common | Y, but **drops the backend `X-Content-Type-Options: nosniff`** (FE-09) |
| `patient-intake` POST | `POST /patient-intake` (admin) | common | Y `{identity, reason_for_visit, resolved_patient_id}` |
| `patient-intake/identify` POST | `POST /patient-intake/identify` (admin) | common | Y `{identity}` |
| `patient-intake/[sid]` GET | `GET /patient-intake/{sid}` | common | Y |
| `patient-intake/[sid]/demographics` POST | backend (admin) | common | Y (`Demographics`) |
| `patient-intake/[sid]/symptoms` POST | backend | common | Y (backend payload type is `SymptomIntake`) |
| `patient-intake/[sid]/answers`, `/decline` POST | backend | common | Y `{answer:{...}}`, `{decline:{...}}` |
| `patient-intake/[sid]/next-question`, `/complete`, `/abandon` POST | backend (no body) | common | Y |
| `patient-intake/[sid]/history` GET | `GET .../history` | common | Y (encounter_limit/date filters not exposed) |
| `patient-intake/[sid]/transfer-to-encounter` POST | backend (admin) | common | Y `{encounter_id}` |
| `patients` POST; `patients/[id]` PATCH | matching (admin) | common | Y (`PatientUpdate` is a full replace; the form sends every field) |
| `patients/[id]/files` POST | `POST /patients/{id}/files` (multipart) | common; **buffers the whole multipart in Next** (FE-11) | Y: file, category, original_filename, description |
| `pre-visit-summaries` POST, GET; `/[id]` GET | matching | common | Y; both GETs DEAD |
| `protected/admin`, `protected/doctor` GET | `/admin/ping`, `/doctor/ping` | common | Y, DEAD (Phase 1 leftovers) |
| `workflows` POST | `POST /workflows` | common | Y `{encounter_id}` |
| `workflows/[id]/resume` POST | backend | common | Y `{decision, rejection_reason, regenerate, expected_regeneration_attempt}` |
| `workflows/[id]/actions` POST, GET | backend | common | POST Y `{action_type:"create_patient_task", title, description}`. GET (DEAD) defaults limit 20, offset 0. |

**Contract verdict: no path, method, parameter-name or body-field mismatch was found, and every `limit` is at or below 100.** The remaining drift risk is structural: `lib/types.ts` is hand-maintained and no test checks it against the OpenAPI schema (FE-21).

---

## 4. Findings

### FE-01: Every login shares one rate-limit bucket (the Next server's IP)
- Severity: **P1**. Confidence: **C**.
- Evidence (`frontend/app/api/auth/login/route.ts:31-37`) sends only one header to the backend: `headers: { "Content-Type": "application/x-www-form-urlencoded" }`.
- The backend keys its login quota on the peer IP: `subject = "ip:" + client_address(peer[0], request.headers.get("x-forwarded-for", ""), settings.traffic_trusted_proxies)` (`backend/app/core/traffic_middleware.py:86-93`).
- The defaults make it small and shared: `traffic_login_per_minute = 10` and `traffic_trusted_proxies = []` (`backend/app/core/config.py:178-179`). Traffic controls are on by default outside tests (`traffic.py:307-316`).
- Problem: every browser login reaches FastAPI from the Next server's single address, so all users share one 10-per-minute bucket.
- Failure scenario: an unauthenticated person sends about 10 bad logins a minute and nobody can sign in. A class demo with several people mistyping passwords locks everyone out (HTTP 429, "Retry later").
- Fix:
  - Forward the real client IP from the BFF (`X-Forwarded-For` taken from `request.headers`, or the trusted proxy header in the deployment).
  - Configure `TRAFFIC_TRUSTED_PROXIES` with the Next server's address.
  - Consider per-account throttling as well.

### FE-02: Detail pages do not check that the record belongs to the patient in the URL
- Severity: **P2**. Confidence: **C**.
- Evidence:
  - `billing/[invoiceId]/page.tsx:29-48` loads `patients/${patientId}` and `invoices/${invoiceId}` independently and never compares `invoice.patient_id`.
  - `medications/[recordId]/page.tsx:22-41` has the same pattern.
  - `counselling/[sessionId]/page.tsx:21-42` has the same pattern.
- Problem: `/dashboard/patients/A/billing/<invoice of B>` renders B's invoice under A's tabs and back-links, and offers "Record payment" or "Correct this entry".
- Failure scenario: a mistyped or stale bookmarked URL. Staff post a payment or correct a medication believing it is patient A's.
- Fix: call `notFound()`, or redirect to the canonical patient, when `record.patient_id !== patientId`. Also render `PatientContextHeader` on every patient sub-page; a shared `patients/[patientId]/layout.tsx` would do this once.

### FE-03: No CSRF or Origin validation on mutating BFF routes
- Severity: **P2**. Confidence: **C** for the absence; **S** for exploitability.
- Evidence (`lib/api-proxy.ts:43-55`): `proxyMutation` reads `request.text()` and forwards it with `"Content-Type": "application/json"`. Nothing checks the incoming Content-Type, `Origin`, `Sec-Fetch-Site` or a token. `auth/login` (`request.json()`) and `auth/logout` have no check either.
- Protection rests entirely on the `SameSite=Lax` cookie (`auth/login/route.ts:53`).
- Failure scenarios:
  - Any same-site origin can POST JSON-shaped `text/plain` bodies to `/api/*` with the victim's cookie. That includes another app on `localhost:<other port>` (same-site with `localhost:3000`) or a sibling subdomain.
  - Logout CSRF.
  - Login CSRF is possible: the attacker logs the victim into the attacker's account. (S)
- Fix:
  - Add a central guard in `proxyMutation`, `proxyUpload`, login and logout that rejects unless `Origin` (or `Sec-Fetch-Site: same-origin`) matches the app origin.
  - Require `Content-Type: application/json` on JSON routes.
  - Optionally use `SameSite=Strict`.

### FE-04: Intake question step hides next-question errors
- Severity: **P2**. Confidence: **C**.
- Evidence (`components/ProgressiveQuestion.tsx`):
  - The `ErrorBanner` showing `nextMutation.error` is only inside the `question !== null` branch (line 142).
  - When `question === null` (lines 112-127) the user sees "There are no further questions right now." with no error.
  - After answer/decline, `onChanged(next ?? result)` (lines 77, 97) falls back to the answer view, whose `current_question` is null.
- Failure scenario: an LLM timeout or 429 on `/next-question` looks like "no further questions". The interviewer moves on or abandons while required items are still missing; only the "Still needed" text hints at it.
- Fix: render the mutation errors outside the branch, and show an explicit "Could not load the next question; try again" state.

### FE-05: Pre-visit failure loses the backend message and wrongly says "Nothing was saved"
- Severity: **P2**. Confidence: **C**.
- Evidence (`components/pre-visit/PreVisitCopilot.tsx:75-86`): after `await generate.mutate(...)`, the code builds the failed view with `message: generate.error ?? "The pre-visit summary could not be generated."`.
  - `generate.error` is React state captured by the closure, so it is stale. The real message is lost, or a previous error's text is shown.
  - The proposals component knows about this pattern: its comment says the hook's error state "this closure would read stale" (`ClinicalProposals.tsx:92-94`).
- Lines 149-156 then always say "No summary was created. Nothing was saved". `IdempotentSubmitter` treats 5xx, 408, 429 and transport failures as *uncertain*, meaning the request may have committed.
- `tests/pre-visit-copilot.test.tsx:252-274` asserts exactly this text for a 504.
- Failure scenario:
  - A 240 s timeout after the backend committed: the clinician is told nothing was saved and regenerates, which creates another immutable version.
  - A 429 "budget exceeded" shows a generic message with no retry guidance.
- Fix: use the `SubmissionResult` returned by `IdempotentSubmitter` directly (as `ClinicalProposals.handleDecide` does) and branch on `uncertain`. Correct the test.

### FE-06: Backend failures shown as empty data
- Severity: **P2**. Confidence: **C**.
- Evidence:
  - `dashboard/page.tsx` has no `ErrorBanner`. A failed `apiGet` gives `<Stat value={...total}>` "—" (line 208) and "No encounters in progress" / "No appointments" (lines 99-104, 139-143).
  - `encounters/[encounterId]/page.tsx:77-80` treats any non-OK summaries or proposals response, 5xx included, as an empty list. The UI then says "No workflow proposals are currently available". The code comment justifies this for 404 only.
  - Decision-history failures become `[]` (line 90).
  - `appointments/new/page.tsx:13-26` shows empty dropdowns with no error, unlike `encounters/new`.
- Failure scenario: during a backend outage the dashboard tells a doctor they have no encounters or appointments.
- Fix: show an `ErrorBanner` or "unavailable" state whenever `!result.ok && result.status !== 404`.

### FE-07: No security headers
- Severity: **P2**. Confidence: **C**.
- Evidence: `next.config.mjs:7-19` has no `headers()` and no `poweredByHeader: false`. `proxy.ts` adds none either.
- Problem: there is no CSP, `X-Frame-Options`/`frame-ancestors` (clickjacking), `Referrer-Policy`, `X-Content-Type-Options`, `Permissions-Policy` or HSTS, and `X-Powered-By: Next.js` is sent. This is a PHI application.
- Fix: add `headers()` with a strict CSP (Next nonce or hash), `frame-ancestors 'none'`, `nosniff`, `Referrer-Policy: same-origin`, and HSTS behind TLS; disable the powered-by header.

### FE-08: Time-zone and locale-dependent rendering
- Severity: **P2**. Confidence: **C** for the counselling default; **S** for server time zone.
- Counselling default time (C): `components/CounsellingSessionForm.tsx:61-63` initialises the `datetime-local` value with `new Date().toISOString().slice(0, 16)`. That is UTC, but the input is read as local time, and line 85 sends `new Date(sessionDate).toISOString()`.
  - In IST (+05:30) the default "When it happened" is 5 h 30 min in the past, and that wrong time is saved if the user does not notice.
  - West of UTC the default is in the future. The backend has no future check.
- Server-side formatting (S):
  - `lib/format.ts:25-32` (`toLocaleDateString`/`toLocaleString` with the default locale and TZ) and the direct `new Date(...).toLocaleString()` calls in `appointments/page.tsx:70-71` and `appointments/[appointmentId]/page.tsx:83-85` run inside Server Components. They print the Node process's time zone (UTC in the distroless image, with no `TZ` set) and give no zone label.
  - Client components that are also server-rendered (e.g. `ClinicalDocumentWorkspace.tsx:119-121`, the visit picker) format again in the browser, which can cause hydration text mismatches and mixed time zones on one page.
  - Date-only fields (`issue_date`, `start_date`) parsed with `new Date("YYYY-MM-DD")` are UTC midnight and show the previous day west of UTC.
- Failure scenario: an appointment booked for 10:00 IST is listed as 04:30.
- Fix:
  - Default with local time, e.g. `new Date(Date.now() - offset)`, or a dedicated helper.
  - Format timestamps on the client with an explicit `timeZone` (user or clinic setting) and render the zone.
  - Format date-only values without `Date` parsing.

### FE-09: File download proxy drops `nosniff`
- Severity: **P3**. Confidence: **C**.
- Evidence: `lib/api-proxy.ts:93-101` copies only `content-type`, `content-disposition` and `content-length`. The backend sets `_DOWNLOAD_SECURITY_HEADERS = {"X-Content-Type-Options": "nosniff"}` (`backend/.../patient_files.py:50`).
- The upload allow-list includes `text/plain` and `text/csv`, and the content type is declared by the client without checking.
- Mitigation already present: `Content-Disposition: attachment` is relayed.
- Fix: relay `X-Content-Type-Options` (or set it globally under FE-07).

### FE-10: Patient and doctor pickers silently capped at 100
- Severity: **P2**. Confidence: **C**.
- Evidence: `encounters/new/page.tsx:24-25` and `appointments/new/page.tsx:15-16` request `GET /patients?limit=100` and `GET /users?role=doctor&limit=100`. The `EncounterForm` and `AppointmentForm` `<select>` controls have no search and no paging.
- Failure scenario 1: patient #101 cannot be chosen for an encounter or appointment.
- Failure scenario 2: `/dashboard/encounters/new?patientId=<#101>` sets a value with no matching option. The `required` select becomes empty and the form cannot be submitted, so the "New encounter" button on that patient's page is broken.
- Fix: a searchable typeahead backed by `GET /patients?search=`, or always include the preselected patient fetched by id.

### FE-11: Uploads are fully buffered on the BFF and hashed in browser memory
- Severity: **P2**. Confidence: **S**.
- Evidence:
  - `lib/api-proxy.ts:74-76` calls `form = await request.formData()`, which parses the entire multipart body into Node memory before forwarding. No size limit was found for route handlers.
  - `lib/idempotent-submission.ts:105-108` runs `subtle.digest("SHA-256", await file.arrayBuffer())`, reading the whole file into browser memory.
  - There is no client-side check of the backend's 25 MiB limit (`config.py:219`) and no `accept=` attribute.
- Failure scenario: a multi-GB upload exhausts the Next server's memory and affects every user, or crashes the tab before the backend's 413.
- Fix:
  - Reject on `Content-Length` above the limit in `proxyUpload`, and stream the body (`duplex: "half"`) instead of re-encoding it.
  - Check `file.size` on the client before hashing.
  - Hash in chunks.

### FE-12: Visit picker (new) uses raw `fetch` with no timeout or detail
- Severity: **P3**. Confidence: **C**.
- Evidence (`components/PatientIntakeWorkflow.tsx`):
  - Line 309: `await fetch(`/api/encounters?${query}`...)`. The same pattern is at line 52 (`refresh`) and line 229 (`HistorySection`).
  - These bypass `clientFetch`'s deadline. A hung proxy leaves "Loading visits…" until the 15 s server read deadline. The error is generic ("Visits could not be loaded") and drops the 401 vs 5xx distinction.
  - Visits are labelled by `created_at` (line 389), not by an appointment time.
  - The classes `stack-form`, `field-label` and `input` are not defined in any stylesheet (also used in `WorkflowActionPanel.tsx:100-104`).
- Fix: use `clientFetch`; surface 401 as "session expired"; define or remove the classes.

### FE-13: Proposal decision errors are reduced to a generic message
- Severity: **P3**. Confidence: **C**.
- Evidence: in `components/proposals/ClinicalProposals.tsx:160-170`, every definitive non-stale failure becomes `DECISION_NOT_SAVED` ("Your decision was not saved."). Stale detection depends on matching the English backend text `"decided by another request"` (backend `clinical_proposal_decision_service.py:96,109`).
- Problem: the backend's 403, 422 and 404 reasons (e.g. rejected modification language) are hidden.
- Fix: switch on `error_code`, not message text, and show `result.message` for 4xx.

### FE-14: Intake asks for the same data twice
- Severity: **P3**. Confidence: **C**.
- Evidence:
  - `IntakeStartForm.tsx:56-63` asks for "Chief concern" (`reason_for_visit`), then `SymptomIntakeForm.tsx:85-91` asks for "Chief concern" again.
  - For a new patient, `PatientIntakeWorkflow.tsx:115-120` renders an empty `PatientForm`, although first name, last name, DOB and phone were just entered in `PatientIdentityPanel`. `demographics_review.known` is available.
  - The "Chief concern" textarea in `IntakeStartForm` has `required` but is not inside a form, so the attribute does nothing; a status note covers it.
- Fix: prefill from the identity and `demographics_review`; drop one of the two chief-concern prompts.

### FE-15: Irreversible clinical and financial actions without confirmation
- Severity: **P3**. Confidence: **C**.
- One click, with no confirmation, does each of these:
  - "Finalize document" (`ClinicalDocumentWorkspace.tsx:147-152`); finalization is terminal.
  - Encounter "Cancel" and "Complete encounter" (`EncounterStatusActions.tsx:18-29`).
  - Appointment "Cancel" (`AppointmentStatusActions.tsx`).
  - "Abandon intake" (`PatientIntakeWorkflow.tsx:168-175, 203-210`).
  - "Issue invoice".
- Only void (`window.confirm`) and file removal (two-step) confirm.
- Fix: a confirmation step for terminal transitions.

### FE-16: Accessibility defects
- Severity: **P3**. Confidence: **C**.
- 22 dashboard pages render `<main className="page|page-wide">` inside the layout's `<main className="shell-main">` (`dashboard/layout.tsx:29`). That is a duplicate landmark and invalid nesting. Examples: `appointments/page.tsx:30`, `patients/new/page.tsx:12`.
- `DecisionDialog.tsx`:
  - It declares `role="dialog" aria-modal="true"` (lines 62-67) but is rendered inline, with no focus trap, no `inert` background and no focus return.
  - `firstFieldRef` is attached to both the textarea (lines 79, 107) and the confirm button (line 130). The button is attached last and wins, so initial focus goes to a *disabled* button in Modify and Reject mode, and the textarea never receives focus.
- `audit/page.tsx:40` has a `<select name="entity_type">` with no label or `aria-label`.
- Login (`app/login/page.tsx`): an `<h2>` (line 62) precedes the page `<h1>` (line 85), and `aria-label` is set on a generic `<div>` (line 65), where it has no effect.
- Good patterns seen:
  - Labels wrap almost every input.
  - `role="alert"` errors and `role="status"`/`<output>` live regions.
  - The progress list uses `aria-current="step"`.
  - Status is conveyed with text, not colour alone.
  - Tables are focusable labelled regions.
  - Buttons and links are real elements; Escape closes the dialog; `:focus-visible` has a ring.

### FE-17: Logout is client-only and does not handle errors
- Severity: **P3**. Confidence: **C**.
- Evidence (`components/layout/LogoutButton.tsx:16-25`): `try { await fetch("/api/auth/logout", { method: "POST" }); router.push("/login"); ... } finally { ... }`.
- Problem:
  - There is no `catch`. On a network error the user stays signed in with no message, and an unhandled rejection is raised.
  - The backend has no revocation endpoint (`auth.py` has only register and login), so a copied JWT stays valid for up to 30 min.
  - The cookie max-age is hard-coded (`login/route.ts:8`) and can drift from `access_token_expire_minutes`.
  - When a token expires mid-form, mutations show the backend 401 text in a banner with no re-login path, and the `from` parameter is ignored after re-login.
- Fix: catch errors; derive max-age from the token's `exp`; on 401 from a BFF call, redirect to `/login?from=` and validate `from` as a same-origin path.

### FE-18: No loading UI or streaming; the only error boundary is at the root
- Severity: **P3**. Confidence: **C**.
- There is no `loading.tsx`, no `<Suspense>` and no `dashboard/error.tsx` or `not-found.tsx`. The encounter page waits on up to about 30 sequential or parallel backend reads (15 s read deadline each) before anything renders.
- A thrown error replaces the whole shell, sidebar included, via `app/error.tsx`.
- The workflow section says "Generating the draft… reload the page to see the result." (`WorkflowSection.tsx:141-144`) and does not poll.
- Fix: add `loading.tsx` and a dashboard `error.tsx`; wrap slow sections (workflow, copilot, proposals) in Suspense; poll or refresh while the workflow is running.

### FE-19: N+1 and duplicate backend reads
- Severity: **P3**. Confidence: **C**.
- `lib/patient-names.ts:17-27` issues one `GET /patients/{id}` per row.
- `documents/page.tsx:60-74` issues one `GET /encounters/{id}` plus one patient GET per row.
- `encounters/[encounterId]/page.tsx:84-92` issues one decisions GET per proposal.
- `getCurrentUser()` is called in `dashboard/layout.tsx` and again in nearly every page (31 files under `app/` call it), with no React `cache()`, so `/users/me` is hit at least twice per navigation.
- Fix: wrap `getCurrentUser` in `cache()`; add batch or embedded names on the backend, or accept the cost with a stated bound.

### FE-20: Code-quality and UX leftovers
- Severity: **P3**. Confidence: **C**.
- Dead BFF routes (8): listed in §1e.
- Unused exports: `isDecided`, `COPILOT_SECTIONS`, `InvoiceLineInput`, `ReviewDecision`, `ProposalDecisionRequest`, `ClinicalProposalGenerateRequest`.
- Unused devDependencies: `@testing-library/jest-dom`, `@testing-library/user-event`, `@vitejs/plugin-react`.
- Two styling vocabularies (`page-content`/`PageHeader`/`DataTable`/`btn` against the legacy `page`/`page-wide`/`data-table`/`button`/`card`). Legacy appears in about 22 pages; the CSS calls it a "legacy layer".
- Duplicated date formatters in `lib/format.ts` and `lib/pre-visit.ts`, each producing a different format.
- `isTerminalStatus` is defined in two modules with different meanings.
- The patient sub-page skeleton (fetch patient, `notFound`, `ErrorBanner`, back link) is copied 9 times.
- `WorkflowActionPanel.tsx:38` prefills a real task title with `"Synthetic follow-up task"`.
- `/dashboard/intake` has no role check (`intake/page.tsx:6-9`); a doctor gets 403 on submit.
- The audit filter offers 5 of the 16 entity types the backend records (`patient_file`, `invoice`, `payment`, `workflow`, `clinical_proposal`, `patient_intake_session`, … are missing).
- Draft invoices cannot be voided in the UI (`InvoiceStatusActions.tsx:17-23`), although the backend allows `DRAFT` (`billing_service.py:60`).
- The file input is not reset after upload (`PatientFileUploadForm.tsx:51-54`); state is cleared but the uncontrolled input still shows the old name.
- The landing page and `package.json` still describe the app as "Phase 1 … minimal application shell".
- There is one `eslint-disable` (`ProgressiveQuestion.tsx:60`, exhaustive-deps; justified). There are no `any`, no TODOs, no `@ts-ignore` and no `dangerouslySetInnerHTML`.
- BFF route params are inserted into backend paths without `encodeURIComponent` (e.g. `clinical-documents/[documentId]/finalize/route.ts:9-10`). Depending on how Next decodes `%2F`, `..` segments could re-target other backend paths with the caller's own token (S, low impact; the backend still authorizes). Fix: validate params as UUIDs.
- Largest files: `globals.css` 1496, `types.ts` 754, `PatientIntakeWorkflow.tsx` 404 (three components), `WorkflowSection.tsx` 327.

### FE-21: Tests cannot detect contract drift and miss the main CRUD and auth flows
- Severity: **P2**. Confidence: **C**.
- Coverage is concentrated on:
  - transport and idempotency (`idempotent-submission`, `direct-fetch-idempotency`, `transport*`, `quota-proxy`: about 1,700 LOC);
  - pre-visit and proposal rendering;
  - money parsing;
  - login error handling;
  - the new visit picker.
- Assertion quality is good where tests exist: exact payloads, key reuse, no-storage checks.
- No tests for:
  - any Server Component page, so the route map and role gating are untested;
  - any route handler path or parameter allowlist (e.g. that `GET /api/encounters` forwards only three params);
  - `proxy.ts`, logout or cookie flags;
  - `PatientForm`, `EncounterForm`, `AppointmentForm`, `IntakeForm`, `IntakeStartForm`/`PatientIdentityPanel`, `SymptomIntakeForm`, `ProgressiveQuestion`;
  - `ClinicalDocumentWorkspace` (submit/finalize/reject/reopen);
  - file upload and delete UI;
  - invoice issue/void and the invoice detail page;
  - audit.
- Every component test stubs `fetch` with hand-written fixtures typed by `lib/types.ts`. Nothing compares those types with FastAPI's OpenAPI. The only real-backend test (`transport-postgres.integration.test.ts`) covers one patient-create replay.
- There is no browser end-to-end test (no Playwright or Cypress). CI does run `npm audit`, type-check, lint, tests and build (`.github/workflows/ci.yml:85-92`).
- One test enshrines a defect (FE-05).
- Fix:
  - Generate types from `/openapi.json` (e.g. `openapi-typescript`) and type-check against them in CI.
  - Add route-handler unit tests.
  - Add a small Playwright smoke suite for the section 6 checklist.

### Verified correct
- **Token handling:** the JWT is only in an httpOnly cookie (`login/route.ts:51-57`); the client receives `{ok:true}`. `NEXT_PUBLIC_*` holds only timeouts (`client-transport.ts:8`). `BACKEND_API_URL` is server-only (`backend.ts:6`, `.env.example`).
- **Auth enforcement:**
  - `proxy.ts` redirects when the cookie is missing.
  - `dashboard/layout.tsx:18-19` validates the token through `/users/me` and redirects on 401/403. Backend 5xx raises the error boundary instead of logging the user out (`session.ts:48-55`).
  - Every BFF returns 401 without the cookie.
  - The backend remains the authority, and UI gates mirror its role dependencies: admin-only patient/encounter/intake/appointment/billing writes, doctor-only documents, assigned-doctor `canAct`/`canDecide`, admin-only file delete.
- **No open redirect:** login ignores `from` and always goes to `/dashboard`.
- **Login form:** `method="post"`, so a submit before hydration cannot put credentials in the URL. Double-submit is guarded; the error text distinguishes credential errors from an unreachable service.
- **Contracts:** all BFF and srv calls match backend paths, methods, query names (`status_filter`, `invoice_status`, `medication_status`, `category`, `entity_type`, `search`, `role`, `status`) and body schemas. Every `limit` is at or below 100. Invoice lines are paged correctly within the 200-line policy.
- **Idempotency:**
  - Every mutation sends an `Idempotency-Key`, and keys are kept for uncertain outcomes (5xx, 408, 429, transport errors, unreadable bodies).
  - Uploads are identified by SHA-256 and refused without Web Crypto.
  - Concurrent identical submits share one request.
  - Nothing is written to storage.
- **Error hygiene:** `readBackendJson` accepts only the exact backend error envelope; transport errors are sanitized and leak no upstream text (tested).
- **No mock data:** dashboard and list counts are backend `total`s; there is no placeholder metric or demo record (apart from the prefilled task title in FE-20).
- **Money:** integer minor units with BigInt; the currency policy matches the backend (`billing_policy.py`), with a backend parity test.
- **Rendering safety:** no `dangerouslySetInnerHTML` or `innerHTML`; React escaping throughout; download filenames come from the backend `Content-Disposition`.
- **Pre-visit and proposal wording:** AI synthesis is labelled separately from record evidence; "unavailable" is never presented as "no history".
- **Container and CI:**
  - The Dockerfile uses a non-root distroless runtime, pinned digests and `npm ci --ignore-scripts`; `.dockerignore` excludes `.env*`.
  - CI runs `npm audit`, `next typegen`, type-check, lint, tests and build.

---

## 5. The formerly uncommitted changes

These were committed during the review as `5f10934`, `5c8935c`, `6244887` and `616edc4`.

**`5f10934` — visit picker and `GET /api/encounters`**
- `app/api/encounters/route.ts` GET:
  - Forwards an allowlist (`patient_id`, `limit`, `offset`) through `proxyQuery`.
  - Backend `list_encounters` is `require_any_role` and scoped, so no new authorization surface is created.
  - `limit` is unvalidated in the BFF, but the backend rejects values above 100 with 422.
  - Correct.
- `PatientIntakeWorkflow.tsx` `TransferToEncounterForm`:
  - Replaces UUID pasting with a picker.
  - Pages through all of the patient's encounters (`offset += items.length`; stops on an empty page).
  - Filters scheduled and in-progress visits client-side, with a defensive `patient_id` check.
  - Preselects when there is exactly one visit; disables submit until a listed visit is chosen.
  - Separates a load error from "no open visits", and offers Refresh and "Create visit (new tab)".
  - `canAttachVisit = user.role === "admin"` matches the backend `transfer_intake_to_encounter` `require_admin` (`patient_intake.py:248`).
  - The idempotency key lifecycle is preserved.
- Weaknesses (FE-12):
  - Raw `fetch` with no deadline.
  - All pages are loaded even though only open visits are needed (status filtering could be done on the backend).
  - The label uses `created_at`.
  - CSS classes are undefined.
  - `replayed` is ignored.
  - After success the intake view is not refreshed.
  - Product note: the transfer copies only `chief_complaint`, `allergies` and `current_medications` (`patient_intake_service.py:833-848`). Symptom details and Q&A answers do not reach the encounter intake record, and so do not reach the AI draft.
- `tests/intake-visit-picker.test.tsx` has 4 meaningful cases: preselect and payload, pagination with `offset=1`, error vs empty plus retry, and non-admin. All mock `fetch`; none covers the route handler.

**`5c8935c` and `616edc4` — login redesign**
- The request logic is unchanged.
- Added: a double-submit guard, `htmlFor` labels, a show/hide password toggle with `aria-pressed`, `aria-busy`, `role="alert"` errors, a reduced-motion spinner and responsive breakpoints.
- Kept: `method="post"`.
- The Sonar fixes raise input-icon contrast, use `Readonly` props, and use `<output>` for status (implicit role `status`; the existing tests use text queries, so they are unaffected).
- Remaining nits (FE-16): heading order and the ineffective `aria-label` on a `div`. Colours are hard-coded in the CSS module rather than using design tokens. `login-transport.test.tsx` still matches the labels "Email"/"Password" and the button `/Sign in/`.
- Not verified: that the tests pass. Nothing was run.

**`6244887` — invoice detail lines**
- `limit=200`, which the backend rejected with 422, becomes `limit=100` plus a second `offset=100` page when `total > 100`. That is correct for the 200-line policy.
- If the second page fails, the first page is discarded and the error is shown, which is acceptable.
- Payments remain at a single 100-row page with no paging.
- The two-page logic is hard-coded, so a future policy above 200 lines would silently truncate.

Overall: the changes are low-risk and improve correctness, and none introduces a contract mismatch.

---

## 6. Browser test checklist for the auditor

Run against the deployed stack (compose `frontend` is bound to `127.0.0.1:3006`) with DevTools open: Network, Application → Cookies, Console.

### A. Auth and session
1. **Admin login.** Go to `/login`, enter the admin email and password, click **Sign in**.
   - Expect `/dashboard`.
   - Cookie `mediflow_access_token` is HttpOnly and SameSite=Lax. Check whether it is `Secure`, and whether it is stored at all on `http://127.0.0.1:3006`; a rejected Secure cookie gives a silent bounce back to `/login`.
   - Response body is `{"ok":true}`, with no token.
2. Click **Show password** and confirm the field toggles. Submit a wrong password and expect an alert with the backend message.
3. **Login lockout (FE-01).** In one browser, submit 11 bad logins within a minute. From a second browser or profile, a *correct* login also gets 429.
4. **Doctor login.** Sign out (top bar **Sign out**), sign in as a doctor.
   - The sidebar has no Patients, Intake or Audit trail.
   - Visit `/dashboard/patients` (admin-only notice), `/dashboard/audit` (redirects to `/dashboard`) and `/dashboard/intake` (the form renders; a submit gives 403 — FE-20).
5. **Expiry.** Delete the cookie in DevTools, then click any link: expect redirect to `/login?from=…`. After login you land on `/dashboard`, not the original page. Then set the cookie to a garbage value and reload `/dashboard`: expect `/login`.
6. **CSRF probe (FE-03).** From a page on another localhost port, auto-submit a form to `http://127.0.0.1:3006/api/auth/logout` and check whether the session is dropped.
7. Response headers on `/dashboard`: confirm that CSP, X-Frame-Options and nosniff are missing and that X-Powered-By is present (FE-07).

### B. Admin: patient, encounter, intake
8. `/dashboard/patients` → **New patient**. Fill First name, Last name, Date of birth, Sex, Phone number → **Create patient**. Expect the patient page. Also submit a 2-character phone: the 422 shows a generic "invalid data" message with no field detail.
9. On the patient page, check **Edit** → **Save changes** and the tabs Overview, Medication history, Files, Billing, Counselling.
10. **New encounter** (from the patient page or `/dashboard/encounters/new`): Patient, Assigned doctor, Reason → **Create encounter**. With more than 100 patients, confirm patient #101 is missing (FE-10).
11. On the encounter, click **Start encounter**, then the Intake records section → **Record intake**. Fill Chief complaint (and optionally allergies and medications) → **Record intake**. Also test **Edit** on the row.
12. **Interview intake.** Dashboard **Start intake** (or `/dashboard/intake`).
    - Type Chief concern, fill identifiers → **Identify patient**.
    - Try a matched patient (**Continue as returning patient**), a new one (**Continue as new patient**) and an ambiguous one (radio choice, or **None of these — register as a new patient**).
    - For a new patient: **Save demographics**, and note that the fields are not prefilled (FE-14).
    - Symptoms → **Continue**.
    - Questions: **Submit answer** or **Record and continue**. Stop the LLM or force a 429 and confirm whether "There are no further questions right now" appears with no error (FE-04).
    - **Complete intake**. Then the **Patient visit** select (one open visit is preselected) → **Attach to visit** → **Open visit**. Also try **Refresh visits** and **Create visit (new tab)**.
    - **Abandon intake** has no confirmation.

### C. Doctor: AI draft and review
13. Log in as the assigned doctor and open the encounter. In **AI documentation**, click **Generate AI draft** (needs an intake). Then reload, because the page does not poll.
14. Review with **Approve draft**, or **Reject…** → reason → **Reject draft** / **Reject & regenerate**. Check the "Regeneration attempt n of m" text and the Revisions list. After approval, check **Open clinical document**, then **Create patient task** (note the prefilled "Synthetic follow-up task") and the "Last action" line.
15. On the document page (`/dashboard/documents/<id>`): **Save draft**, **Submit for review**, **Finalize document** (no confirmation), or **Reject…** → **Confirm rejection** → **Reopen for editing**. Repeat as admin: read-only.
16. **Review queue** (`/dashboard/documents`): the Pending review, Drafted, Finalized, Rejected and All tabs, with patient names.
17. **Pre-Visit Copilot** on the encounter: **Generate summary**, and **View previous versions** once there are 2 or more. Force a failure (stop the LLM or exhaust the AI quota) and check whether the message is generic and says "Nothing was saved" (FE-05); afterwards, check whether a summary was in fact created.
18. **Proposals:** **Generate workflow suggestions**, then on a card **Accept** / **Modify** / **Reject** → dialog → confirm.
    - Check focus placement (FE-16), the Escape key, and that the modification guard blocks text like "stop metformin".
    - **Refresh this proposal**; expand **All recorded decisions**.
    - Decide the same proposal in two tabs and expect the stale message.

### D. Appointments, billing, files, medications, counselling
19. `/dashboard/appointments` → **New appointment**: Patient, Doctor, Start time, End time, Reason → **Schedule appointment**. Compare the displayed start with what was entered (time zone, FE-08). On the detail page try **Mark completed** and **Cancel**. As a doctor there are no actions.
20. **Billing tab** → **New invoice**: Currency, Description, Quantity, Unit price, **Add another line**, Tax, Due date → **Create draft invoice**.
    - Then **Issue invoice**, and **Record a payment** (Amount, Method, Reference → **Record payment**).
    - Overpay: the server refuses. **Void invoice** confirms first.
    - Try `1e3`, `12.345` and a JPY decimal: they are refused.
    - Open `/dashboard/patients/<A>/billing/<invoice of B>` and confirm it renders (FE-02); repeat for `/medications/<id>` and `/counselling/<id>`.
21. **Files tab:** choose a file and Category → **Attach file**. The input keeps the old name (FE-20).
    - Click the filename to download, then check the response headers and whether `nosniff` is missing (FE-09).
    - As admin, **Remove** → **Confirm removal**.
    - Upload a file over 25 MB and watch Next server memory and the error (FE-11).
22. **Medication history** → **Add entry** → **Add to history**; open the entry → **Save changes**.
23. **Counselling** → **Record a session**: check that the "When it happened" default equals the local time now (FE-08 says it will be off by the UTC offset) → **Record counselling session**.

### E. Audit and resilience
24. `/dashboard/audit` as admin: filter by each entity type and confirm the actions from steps 8–23 appear. Invoice, file and workflow events cannot be selected in the filter (FE-20). Check that pagination works.
25. **Error vs empty (FE-06).**
    - Stop the backend entirely and reload `/dashboard`. Expect the root "page could not be loaded" boundary: `/users/me` fails, so the shell disappears (FE-18).
    - A *partial* failure shows FE-06. With the backend up, reload `/dashboard` quickly about 30 times in a minute: each load makes about 10 reads against the 300-per-minute per-user API quota. Once lists start returning 429, the page shows "—" and "No encounters in progress" / "No appointments" with no error banner.
    - On an encounter page during the same quota exhaustion, the proposals section says "No workflow proposals are currently available".
26. Keyboard-only pass: Tab through the login form, sidebar, a DataTable, the decision dialog and the intake steps, and check that focus stays visible.
