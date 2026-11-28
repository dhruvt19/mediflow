# MediFlow live demo runbook — Friday 27 November 2026, ~1 PM

Everything here runs on your laptop against your existing local data (PostgreSQL on 5545,
Elasticsearch, Qdrant) and the live Claude model (`claude-sonnet-5` since 28 Nov; it was
Claude Opus 5.5 on 27 Nov and Groq before that). All patients are synthetic.

## 0. Tonight (5 minutes, once)

1. **Qdrant port — fixed on 27 Nov at 01:27.** Windows had reserved ports 6249–6348, so
   Docker could not publish Qdrant's port 6333. The Windows default dynamic port range
   (49152–65535) is restored permanently and Qdrant answers on 127.0.0.1:6333. If
   `check-demo.ps1` ever reports a reserved port again, in an **Administrator** PowerShell:
   `net stop winnat`, `net start winnat`, then `docker restart mediflow-qdrant`.

2. **Qdrant search token (renew weekly).** By design the app's Qdrant tokens expire seven
   days after they are issued. `check-demo.ps1` shows how long is left. To renew (checks
   the server key first, and changes only the two token lines of `backend\.env`):
   `backend\.venv\Scripts\python.exe scripts\demo\qdrant_tokens.py renew --apply`, then
   restart the API.

3. Run `scripts\demo\check-demo.ps1` — only "API/Web app not answering" may fail tonight.

(The three AI calls interrupted on 4 and 18 November no longer block AI: an interrupted
call now frees its slot after 5 minutes. No `.env` change is needed.)

**The UI changed overnight.** At 03:14–03:19 on 27 Nov the frontend redesign (branch
`claude/frontend-redesign`) was copied into this folder, its new packages were installed,
and the web app was rebuilt and started on port 3000. That redesigned build is now what the
demo shows. Checked at 03:45: type-check, lint and 254 frontend tests pass, `/login` serves,
and every button named in the demo script below still exists. Logging in and clicking
through was **not** tested overnight, so rehearse the whole script once on the new UI.
**Decision (27 Nov morning): keep the redesigned UI for the demo.** Re-checked that
morning: the copy here still matches the redesign branch tip (9360106) and `/login`
answers on ports 3000 and 3100. Only if the rehearsal breaks: ask Claude to restore the
26 Nov UI (saved in git as `refs/backups/overnight/12-docs`) and rebuild (~2 minutes). A second preview of the redesign runs on port 3100 (from
`C:\Users\USER\Downloads\Mediflow-ui`); it is not needed for the demo.
If you change frontend code again, start with `start-demo.ps1 -Rebuild`.

## 1. Morning checklist (start ≥ 60 minutes before 1 PM)

- Laptop on charger; Windows Update paused; notifications off (Focus assist);
  sleep disabled; close heavy apps. Browser zoom ~110% for the projector.
- Start **Docker Desktop** and wait for "Engine running".
- `powershell -ExecutionPolicy Bypass -File scripts\demo\start-demo.ps1`
  → must end with **READY**. (Stop later with `scripts\demo\stop-demo.ps1`.)
- Log in (accounts below). Use a normal window for **Admin** and an InPrivate window for
  **Doctor 1**, so you never log out during the demo.
- **Warm-up + backup draft:** run the whole script once (section 2) with a rehearsal
  patient. The first AI draft after a restart is slower (search models load). Leave that
  draft *Awaiting review* as your backup.
- **Record a backup video** of the warm-up run (Win+Alt+R, Xbox Game Bar). Keep it on the
  desktop.
- At the venue, after connecting to the network: run `scripts\demo\check-demo.ps1` again.
  If `api.anthropic.com` is unreachable, switch to your phone hotspot.

Accounts: `admin@mediflow.example.com`, `doctor1@mediflow.example.com`
(passwords are in `secrets\presentation-accounts-20261123.json` — never open that file on
the projector).

## 2. Demo script (~10 minutes)

The case is chosen to match a protocol in the hospital knowledge base
(**Adult Hypoglycemia Management Protocol**), so retrieval is relevant.
Backup case: C. difficile → **Contact Isolation SOP** (see 2b).

**Act 1 — Login and roles (1 min, Admin window).** Log in, show the dashboard. Say: admins
register patients and run intake; only the assigned doctor can approve clinical documents.

**Act 2 — New patient and AI intake interview (3 min, Admin).**
- **Intake** ("Appointment & patient intake") → new patient → **Demographics**: synthetic
  patient, e.g. *Arjun Mehta*, DOB 1972-05-10 → Save demographics.
  (Avoid placeholder surnames such as "Patient" or "Test".)
- **Reason for today's visit**: type only the *Chief concern*
  *"Shaky, sweaty and confused this morning before breakfast"* and leave the symptom detail
  fields empty, so the AI asks for them.
- The AI asks one question at a time. **Answer each in one short sentence**:

| AI asks about | Answer to type |
|---|---|
| When it began | It started this morning around 7 am. |
| How long | About two hours. |
| Other symptoms | I felt dizzy and my heart was racing. |
| Medications | I take insulin glargine 20 units at night and metformin 500 mg twice a day. |
| Allergies | No known allergies. |
| Anything else | I skipped dinner last night. |

- **Complete intake** → under *Attach interview to visit* click **Create visit (new tab)**:
  assign Doctor 1, reason *"Shaky and sweaty before breakfast"*, save → back on the intake
  tab **Refresh visits** → select it → **Attach to visit**.
  (Tip: create the visit before the demo starts if you want to save a minute.)

**Act 3 — AI documentation with RAG (4 min, Doctor 1 window).**
- Encounters → open Arjun's visit → **Start encounter** (if still Scheduled) →
  **Generate AI draft**. It usually takes ~10–20 s; up to ~1 minute if the provider asks
  us to wait (the first draft after an API restart has taken longer). Keep talking (architecture: LangGraph workflow, hybrid search, human review).
- Show:
  - **Subjective** — each line is the patient's recorded answer under its label.
    Grounding only keeps sentences it can trace to the record.
  - **Assessment / Plan** — "Clinician … required". The AI is not allowed to diagnose or
    prescribe; the red "insufficiently grounded" banner is shown for that reason.
  - **Relevant protocols** section at the end of the draft — the hospital protocols the
    search found relevant, cited by chunk ID (built by the system, not written by the AI,
    and "not applied to this patient"). These citations are saved in the approved document.
  - **Source evidence** — the AI-written search query and the ranked protocols
    (Hypoglycemia protocol at rank 1–2), from hybrid keyword + vector search with re-ranking.
  - Model and prompt version in the right rail.
- **Approve draft** → **Open clinical document** → type a short assessment/plan as the
  doctor → Save → **Submit for review** → finalize (since the evening of 27 Nov a dialog
  asks "Finalize this document?" — click **Finalize document**; abandoning an intake asks too).
- Back on the visit: **Post-approval actions** → create a follow-up task/appointment.

**Act 3b — RAG on its own: Knowledge search (2 min, either window).** Sidebar →
**Knowledge search**. No AI model is called here; this is the retrieval engine.
- Click **C. difficile isolation** → **Search protocols**: Contact Isolation SOP at #1, with
  re-rank, semantic, keyword and fusion scores for every passage.
- Switch the strategy to *Keyword only* and then *Semantic only* to show the two retrievers
  that hybrid search combines.
- Click **Off-topic: ankle sprain** → Search: "No relevant protocol found". The relevance
  cut-off refuses to return unrelated documents instead of guessing.

**Act 4 — Operations (1–2 min, Admin).** Audit trail: every change, every record a user
opened ("patient viewed", "clinical document viewed"), every refused access ("access
denied") and file downloads are recorded, append-only. Use the entity filter
(e.g. *workflow* or *clinical_document*) to cut through the many "patient viewed" rows the
list pages create, and show **Export CSV**. Then Appointments, and Billing on
*Nisha Presentation* (invoice INV-000001, fully paid).
Optional: on the visit page, **Pre-Visit Copilot → Generate summary**. Its narrative now
keeps only sentences the record supports and says how many it withheld. Since 28 Nov the
prompt (v4) asks the model to copy each recorded fact as a "Field: value" line under the
record's own field name, which the check keeps (one live Sonnet 5 check on 28 Nov: every
line and claim kept, the conflicting allergy left out); if it still rewords everything the
panel says **AI narrative withheld**, and the recorded facts below it are complete. The audit trail's Actor column and the visit's
Assigned doctor now show staff names for the Admin (a doctor still sees "you").

### 2b. Backup case (C. difficile)
Manual intake fields: Chief complaint *"Six watery stools daily for 4 days after a
clindamycin course; suspected C. difficile infection"*, Allergies *"Penicillin (rash)"*,
Medications *"Clindamycin 300 mg q6h (completed)"*, Notes *"Hospital inpatient, shared room"*.
Retrieval returns the **Contact Isolation SOP** at rank 1–2.

## 3. If something goes wrong

| Symptom | What to do |
|---|---|
| "Generating draft…" for up to a minute | Normal when the provider is busy or rate-limits us; the app waits and retries. Keep talking. |
| "AI provider busy" / workflow error | Wait one minute, then press **Generate AI draft** again. |
| Subjective says "Insufficient evidence…" | The model reworded instead of copying. **Reject… → Reject & regenerate** with the reason "Copy each intake entry as 'Label: recorded text'". |
| No internet / AI provider unreachable | Phone hotspot. Otherwise open the morning backup draft, the finalized document for Nisha Presentation (http://127.0.0.1:3000/dashboard/documents/b9bd5251-52be-4a5a-9026-0ec035e00dd2), or play the backup video. |
| A page shows an error | Refresh once; run `scripts\demo\check-demo.ps1` in a terminal off-screen. |
| Port or Qdrant problem after a reboot | `check-demo.ps1` prints the exact fix (section 0, step 1). |
| Knowledge search fails / "search token expired" | Renew the Qdrant tokens (section 0, step 2), then restart the API. |
| Draft has no "Relevant protocols" section | Rare since 27 Nov (the best match is now always cited when it passed the relevance cut-off). If it happens, the AI's query listed only symptoms: show **Source evidence**, then Act 3b (Knowledge search) with a typed query. |
| "Only the assigned doctor may …" / "Only a doctor caring for this patient may decide" | Approving, rejecting and deciding AI suggestions are clinician actions since 27 Nov. Do them in the **Doctor 1** window. |
| Follow-up appointment "failed: overlap" | The message now lists the doctor's next free times; pick one of them. |

**Off-topic cases are now safe to show:** an ankle sprain or asthma case gets "No relevant
hospital protocol was found" instead of unrelated documents. The AI workflow suggestions
still work but their output is less consistent — show them only if you have time.

## 4. Questions you are likely to get (honest answers)

- **Why are Assessment and Plan empty?** Deliberate safety design: the AI drafts only what
  the record supports; diagnosis and treatment stay with the clinician (human-in-the-loop,
  with LangGraph pausing for review).
- **How do you stop hallucinations?** Claim-level grounding: each sentence of a patient
  section must be traceable to the authorized record. Unsupported sentences are withheld
  and reported by fingerprint. Contradictions, conflicting records and injected
  instructions are never restated.
- **How good is retrieval?** On a 15-query golden set over 20 synthetic protocols
  (43 chunks): Recall@3 = 1.00, MRR@5 = 0.90. A calibrated cross-encoder cut-off (−5.0)
  rejects off-topic questions: all 12 tested off-topic queries scored ≤ −9.2, every
  relevant passage ≥ −1.4, so recall is unchanged. Limit: a small, author-labelled test set.
- **Does the AI see who the patient is?** No name or exact date of birth is sent to the
  external model — only an internal ID, age and sex plus the clinical intake. Data is
  synthetic; real data would still need a data-processing agreement.
- **How is it tested?** 1,714 offline backend tests (plus 14 isolation guards), 1,303
  database-backed tests that CI now runs too, four acceptance suites on throwaway services
  (security 203, connected 28 + 5, lifecycle 23, transport 1), 240 frontend tests, and
  lint/type/pylint gates — all passing on 27 Nov. An independent audit is in
  `reports/independent-project-audit/`, with the fix status in
  `REMEDIATION_STATUS_20261127.md`.
- **Who can create accounts? How are passwords protected?** Only an admin can create
  accounts. New passwords need ≥ 10 characters with letters and digits and are checked
  against common passwords; bcrypt hashing; login is rate-limited per address and per
  account.
- **Is it production-ready?** No — it is a working prototype with synthetic data. Still
  missing for production: TLS and SSO/MFA, monitoring, automated backups, clinical
  validation, and a data-processing agreement before any real patient data goes to an
  external model.
- **What changed recently?** (if asked) An independent audit found 51 issues. The 11
  critical code issues were fixed on 26 Nov, and 11 more medium-priority ones plus three
  partial fixes overnight on 27 Nov (section 5), each with new tests. Open: production
  hosting (TLS, SSO/MFA, monitoring, backups), database-role hardening that needs schema
  migrations, and the UI/accessibility items.
- **Who may approve AI output?** Only the visit's assigned doctor may approve or reject a
  draft, and only a doctor caring for the patient may decide an AI suggestion. Admins can
  read them but get a 403 if they try to decide.

## 5. Fixed on 26 November (independent audit IDs)

| ID | Fix |
|---|---|
| AUD-001 | Drafts keep sentences copied from the record; "C. difficile" no longer split |
| AUD-002 | Drafts cite the relevant hospital protocols (system-built, chunk IDs) |
| AUD-003 | Calibrated relevance cut-off: off-topic questions get "no relevant protocol" |
| AUD-004 | An interrupted AI call frees its slot after 5 min instead of blocking AI forever |
| AUD-005 | Rate limits are waited out and retried; failures show a clear "busy, retry" message |
| AUD-006 | Admin-only account creation; stronger rules for new passwords |
| AUD-007 | Reads, refusals, downloads and exports are audited; admin CSV/JSON export |
| AUD-008 | No name or date of birth is sent to the external model (age instead) |
| AUD-009 | Login limits per account as well as per address; client address forwarded |
| AUD-010 | Pre-visit summary shows only supported sentences; uses the visit's interview |
| AUD-011 | ~1,290 database tests added to CI; orphaned security test now runs |
| AUD-038 | Open: production hosting (TLS, SSO/MFA, monitoring, backups) |

Also new: interview answers (onset, duration, other symptoms, concerns) reach the visit,
the Knowledge search page, and the `scripts\demo` start/check/stop scripts.

## 6. Fixed overnight on 27 November (backend only)

| ID | Fix |
|---|---|
| AUD-012 | Voiding locks the invoice like payments do: no payment can land on a void invoice |
| AUD-013 | A linked visit must belong to the same patient (appointments, AI suggestions, summaries); a missing one is a 400, not a 500 |
| AUD-015 | Only the assigned doctor may reject a draft; only a doctor may decide an AI suggestion |
| AUD-016 | Unsafe `Idempotency-Key` → 422 (was 500); free-text correlation IDs replaced by a server ID |
| AUD-018 | Upload contents must match the declared type (an `.exe` sent as PDF is refused); file bytes are deleted only after the database delete commits |
| AUD-019 | Request bodies over 5 MiB (uploads: 26 MiB) are refused before authentication or routing |
| AUD-020 | Data blocks can no longer open or close prompt sections; echoed delimiters are stripped |
| AUD-025 | Unset `APP_ENV` no longer silently accepts the default secret; secrets hidden from logs; CORS origins validated (the JSON-list value in `.env` was being mis-parsed) |
| AUD-029 | A clashing follow-up appointment now proposes the doctor's next free slots |
| AUD-042 | Unsafe AI suggestions give a clean "rejected, try again" (502) instead of a 500; directive rationales are dropped; long evidence is shortened with an explicit note |
| AUD-049 | AI suggestions honour the visit scope and history limit from the request |
| AUD-028 (part) | An AI rate limit is identifiable from the log line (error code, type, agent, model, retry-after) |
| AUD-045 (part) | A draft can no longer be edited after its visit is completed or cancelled |
| AUD-051 (part) | AI suggestions record the model that produced them |
| AUD-007 (follow-up) | Opening a pre-visit summary or interview history is now actually saved in the audit trail |

Every overnight step is saved as a git backup (`git for-each-ref refs/backups`), not on
the branch. Your files were never reset. To undo one fix, ask Claude, or compare it with
`git diff refs/backups/overnight/<previous> refs/backups/overnight/<step>`.

**Frontend redesign:** made in its own folder (`C:\Users\USER\Downloads\Mediflow-ui`,
branch `claude/frontend-redesign`, 2 commits) and then copied into this folder at 03:14 and
rebuilt at 03:19, so the demo now uses it (see section 0). For the UI the backend changes
above only add one optional response field (`alternative_slots`) and new error codes for
admin decisions; its 254 unit tests (which mock the API) pass.

## 7. Changed on the evening of 27 November (read before the next demo)

**Run `scripts\demo\start-demo.ps1 -Rebuild` once.** The frontend changed (search pickers,
intake review, security headers), and the served build is from before these changes.

What you will notice:

- **Everyone signs in again.** Sign-in tokens now carry issuer, audience, ID and version
  claims, so tokens issued earlier are refused. Signing out now ends the session on the
  server, and any user can end all of their own sessions on every device
  (`POST /api/v1/auth/logout-all`).
- **Five wrong passwords lock an account for 15 minutes** (`LOGIN_LOCKOUT_THRESHOLD`,
  `LOGIN_LOCKOUT_MINUTES`). If a demo account locks, wait it out; nothing else is needed.
- **Doctors see a patient only through their assigned visit or a booked appointment**
  (AUD-024). In patient history, other doctors' finalized notes are visible; their drafts
  are not. Use the assigned doctor's account for the demo flow.
- **Patient and doctor pickers are searchable:** type part of a name (AUD-033).
- **Intake answers say where they came from:** "Extracted by AI from the answer" or
  "Patient's own words". Other fields the patient mentioned appear under "Mentioned but not
  confirmed" for staff to check (AUD-022). The
  visit page has an **Edit intake** link that opens the form pre-filled (AUD-048).
- **A workflow interrupted mid-save is repaired when opened** ("Restoring this workflow's
  records…") instead of showing a half-saved state (AUD-026).
- **Knowledge search is about 6× faster locally** (about 12 s → 2 s per search). The
  service URLs default to `127.0.0.1` instead of `localhost`, which on Windows waited about
  2 s per new connection. Under many simultaneous searches it is still CPU-bound (AUD-027).

Behind the scenes:

- The demo database (5545) was upgraded to the current schema with a backup first. The API
  now signs in as the least-privilege `mediflow_app` role; the owner login is used only for
  migrations. Backups are in `secrets\backups\`.
- Saved draft revisions record which knowledge passages they cited (document version,
  SHA-256 and index generation), so a later re-ingestion cannot silently change them (AUD-021).
- Prompt texts are version-locked by a test, and a replay gate re-checks real captured model
  outputs on every CI run (AUD-023).

Added on the night of 27–28 November:

- The demo database was upgraded again (to `b8d3e6f1a7c4`, backup
  `secrets\backups\5545-mediflow_recovery-pre-a1f4-b8d3-20261128-025408.dump` first). The API
  refuses to start on an older schema, so this was required before the next demo.
- **Sign-in is unchanged by default.** Single sign-on through an identity provider exists but
  stays off until `OIDC_*` is configured ([docs/operations/SSO.md](docs/operations/SSO.md)).
- `/api/v1/metrics` now needs an administrator (or `METRICS_TOKEN`). `check-demo.ps1` is not
  affected: it only reads `/health` and the overall knowledge status, which stay public.
  The per-backend knowledge detail is shown to administrators only.
- Every AI output records which provider, model and prompt produced it.
- Under heavy simultaneous use, knowledge search answers "busy, try again shortly" instead
  of making everyone wait. A demo with a few people is not affected.
- Optional, recommended once: `cd backend` then `python -m app.rag.cli ingest` rebuilds the
  hospital knowledge index as a new generation that records which embedding model built it
  (and indexes section text). Until then search works as before; the API logs one warning
  that the live generation has no recorded model.
