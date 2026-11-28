# 04 — Frontend Audit

Scope: `frontend/` (Next.js 16.4.6 App Router, React 19.2.8, TypeScript 5, Vitest 5). Line-by-line review: [`working-notes/frontend_static_review.md`](working-notes/frontend_static_review.md) (inventory, route map, 49 BFF handlers, FE-01…FE-21). This report consolidates and adds runtime/browser evidence.

## 1. Execution results

| Check | Result |
|---|---|
| `npm ci` (lockfile) / `npm audit` | pass / 0 vulnerabilities |
| `tsc --noEmit`, `eslint .` | clean (on `9579ca9`+diff and on HEAD `616edc4`) |
| Vitest | 13 files, **213 tests pass** |
| `next build` (standalone) | pass, 29 static + dynamic routes |
| Browser (built-in Chromium, production build) | login, dashboard, encounter review/approve, patients list, billing detail, tablet viewport, sign-out: all rendered with **no console errors** |

## 2. Architecture and data flow

* Pages are server components that call `apiGet` (server-side, Bearer from httpOnly cookie); mutations go through 49 route handlers under `app/api/**` that proxy to FastAPI with timeouts, idempotency keys and strict error-envelope validation (`lib/api-proxy.ts`, `lib/request-transport.ts`, `lib/idempotent-submission.ts`).
* `proxy.ts` only checks for the cookie's presence (documented as UX-only); authorization is enforced by the backend — verified (doctor visiting admin pages receives backend 403/404).
* **Real data only:** no mock/demo data or hard-coded metrics were found; the dashboard counts in the browser matched records created by the audit probes.

## 3. Verified working (browser-level)

| Workflow | Evidence |
|---|---|
| Login → role-aware dashboard (doctor: encounters in progress, scheduled, appointments) | screenshot in run; values match API |
| Encounter page shows AI draft with "AI generated / Awaiting review" badges, provenance labels, insufficiency banner, model + prompt version, source passages with ranks | page text captured |
| **Approve draft** button → BFF → API → LangGraph resume → document persisted; page updates to "completed… Open clinical document" | page text captured |
| Admin patient list; stored XSS payload rendered as inert text | DOM check: 0 `<img>` in main, text present |
| Sign-out clears session and returns to login | — |
| Tablet 768 px: no horizontal overflow, top navigation collapses, all inputs labelled | DOM metrics |

## 4. Defects (consolidated)

| Issue | Sev | Summary | Evidence |
|---|---|---|---|
| AUD-009 | P1 | Login BFF does not forward client IP → one shared throttle bucket for all users | code + backend throttle verified |
| AUD-014 | P2 | Billing/medication/counselling detail pages do not check record ↔ patient ownership | **browser-confirmed** (patient 1 invoice under patient 2 URL) |
| AUD-017 | P2 | No CSP/X-Frame-Options/nosniff/Referrer-Policy/HSTS; `X-Powered-By` exposed; no Origin/CSRF check on BFF mutations; download proxy drops `nosniff` | header probe |
| AUD-030 | P2 | Backend errors shown as empty states ("No encounters"); next-question errors hidden; pre-visit failure message wrong | code |
| AUD-031 | P2 | Hand-written types; tests mock fetch; no contract/E2E tests | code |
| AUD-032 | P2 | Counselling default time uses UTC in a local input | code |
| AUD-033 | P2 | Patient/doctor pickers capped at 100, no search | code |
| AUD-018 (FE-11) | P2 | Uploads fully buffered in BFF and hashed in browser memory | code (suspected) |
| AUD-043 | P3 | No confirmations for irreversible actions; dialog focus bug; no `loading.tsx` | code |
| AUD-044 | P3 | N+1 patient-name fetches; `/users/me` twice per navigation | code |
| AUD-048 | P3 | Intake asks for the same data twice | code |

## 5. Verified correct

Token never reaches browser JS (httpOnly; nothing in storage); login ignores `from` (no open redirect); every mutation sends an Idempotency-Key; error envelopes are strictly validated; money uses integer minor units; no `dangerouslySetInnerHTML`, no `any`, one justified eslint-disable; role gating in UI mirrors backend; AI content is consistently labelled as AI-generated / not final.

## 6. Accessibility and responsiveness

Labels present on all inputs checked; keyboard focus issue in `DecisionDialog`; no automated axe checks; responsive at 768 px (NFR-017). WCAG 2.1 AA (NFR-009) is **not verified** — no audit tooling in CI.

## 7. Scores

Implementation 88 · Verified 80 · Production 50 — see 14.
