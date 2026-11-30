# MediFlow presentation walkthrough — 23 November 2026

## Result

The local application is running at http://127.0.0.1:3000, with FastAPI at
http://127.0.0.1:8000. The primary feature families were exercised using actual
application requests and a browser walkthrough. This is a local synthetic
demonstration, not exhaustive correctness, a clean container release, or clinical
acceptance.

The live Groq provider (`openai/gpt-oss-120b`), local embedding/reranking,
authenticated Elasticsearch/Qdrant retrieval, persisted graph review and
regeneration all executed. However, automatic report quality is not sufficient
to call the project fully reliable: the initial encounter report withheld the
entire subjective history; regeneration recovered only part of it. The final
complete note was manually assembled from the reviewed intake after AI draft
approval. Its text explicitly identifies those manual corrections.

## Persistent presentation records

- Patient: **Nisha Presentation**, synthetic; DOB 14 February 1984.
- Patient ID: `e16f45f7-a3ca-421c-9a00-9e90e3661a75`.
- Completed encounter: `20eb5727-c68a-4f4e-b474-7ea0baf2324d`.
- Completed interview: `ccf29d92-321f-4a67-a054-f3ae48f11182`.
- Workflow: `f08cf435-3e69-5d04-9f41-ed519127e574`, completed after review.
- Final reviewed AI-assisted document: `b9bd5251-52be-4a5a-9026-0ec035e00dd2`,
  **finalized, version 4**.
- Invoice `INV-000001`: INR 600.00, two charges, two recorded synthetic
  settlements, zero balance. No money was transferred.
- Follow-up: 26 November 2026, 10:00–10:20 Asia/Calcutta, local synthetic
  appointment. No external calendar or notification was used.
- A patient task and unsent communication draft were persisted separately.

[Open finalized document](http://127.0.0.1:3000/dashboard/documents/b9bd5251-52be-4a5a-9026-0ec035e00dd2)

Three persistent accounts were created: `admin@mediflow.example.com`,
`doctor1@mediflow.example.com` and `doctor2@mediflow.example.com`. Their generated
passwords are in the ignored private file
`secrets/presentation-accounts-20261123.json`, and were supplied directly to the
owner. No existing password or role was changed.

## Feature checklist

- **Authentication and roles:** all three accounts authenticated; identity and
  role endpoints passed. Browser login/logout passed for administrator and Doctor
  1. Doctor 2 was authenticated through the API. Anonymous chart access,
  doctor-to-admin access and cross-doctor encounter access were rejected.
- **Patient record:** new patient created through browser intake; demographics
  read/updated; returning-patient matching and list pagination exercised.
- **Patient interview:** full browser symptom history and six answers recorded;
  empty-extraction failure reproduced; a fresh interview completed after the
  fix with zero required fields missing. Explicit transfer created the encounter
  intake once; replay returned the existing record. History retrieval, explicit
  question decline, refusal to complete missing intake, and abandonment passed.
- **Encounter lifecycle:** scheduling, in-progress, completion and cancellation
  exercised on owned synthetic encounters; terminal reopening rejected. Doctor
  2 could read its own assigned encounter and not Doctor 1's.
- **Medication history:** two existing medicines, detailed fields, listing,
  individual read, note correction, on-hold and resumed states passed. These are
  historical records, not prescription orders.
- **Attachments:** upload, catalogue, metadata, byte-for-byte download, same-key
  replay and role denial passed. A separate disposable synthetic attachment was
  deleted and subsequently returned 404. The presentation attachment remains.
- **Counselling:** create, history list and correction passed; browser history
  displayed the recorded session and follow-up flag.
- **Billing:** draft, issue, partial settlement, full settlement, line items,
  payment ledger, overpayment rejection, role denial and separate draft void
  passed. The browser charge-display bug was reproduced and corrected; both
  invoice lines and payments are now visible.
- **Appointments:** create, list, completion, cancellation, overlap rejection
  and workflow-created follow-up passed; browser list showed the follow-up.
- **Manual documents:** create, edit, stale version rejection, submit, reject
  with reason, reopen, resubmit, finalize and terminal edit denial passed.
- **Knowledge retrieval:** real lexical, semantic and hybrid retrieval executed.
  The first lexical request returned 503; a later warm lexical retry passed.
  Authenticated backends reported healthy, with retained corpus data. Relevance
  for the respiratory case remains poor; successful HTTP is not useful evidence.
- **Pre-visit summary:** live generation and immutable version history
  exercised. A schema-contract fix produced a narrative, but remaining content
  and context defects below prevent a clean quality pass.
- **AI encounter documentation:** live model generation, durable human-review
  pause, revision feedback, regeneration, revision history, stale-review
  rejection, cross-doctor denial, approval and persisted draft passed. Missing
  observations were not filled with invented vitals or tests. Source review
  found incomplete patient-history coverage; the final note was manually edited.
- **Workflow suggestions:** initial unknown category caused HTTP 500; adding
  the allowed category names to generation instructions enabled successful
  generation. Acceptance in the browser, modification, rejection, immutable
  decision history and closed/stale-decision rejection passed.
- **Workflow actions:** pre-approval action rejected; after approval the task,
  communication draft and follow-up appointment each succeeded. Each same-key
  replay returned the same execution and resource identity. Listing and resource
  reads passed. No message was sent.
- **Review queue and audit:** pending/finalized document queries and admin
  audit trail passed; doctor audit access was rejected. Browser role navigation,
  dashboard, encounter, patient, medication, file, billing, counselling,
  appointment and finalized-document views were inspected.
- **MCP:** official in-process SDK transport discovered six read tools and
  successfully called all six against the new records. Cross-doctor encounter
  access was rejected. This does not mean the live graph autonomously called MCP.
- **Usage controls:** original store retained; the same three historical
  uncertain leases remained after the walkthrough. No quota reset, new quota
  namespace or limit increase was used. Liveness works; readiness remains 503.

## Source fixes made during this walkthrough

1. `backend/app/services/intake_questioning.py`: a structurally valid empty
   extraction now retains the targeted answer verbatim through the existing
   fallback. This avoids losing required information after a recorded answer.
2. `backend/app/llm/structured.py`: typed calls now tell the model the actual
   Pydantic JSON output schema, while preserving local validation and retries.
   Previously several prompts requested JSON without telling the model its
   expected keys; optional schemas could silently accept unrelated empty output.
3. `backend/app/services/clinical_proposal_generator.py`: explicitly supplies
   the allowed proposal category vocabulary; safety validation remains active.
4. Invoice detail page: requests at most 100 lines per API call, fetching the
   second page when required, instead of sending the rejected `limit=200`.
5. `.gitignore`: excludes runtime patient-upload storage from source control.

Made after the walkthrough run, later on 23 November:

6. Completed-interview visit attachment
   (`frontend/components/PatientIntakeWorkflow.tsx`, intake session page,
   `frontend/app/api/encounters/route.ts`): the administrator now picks the
   patient's open (scheduled or in-progress) visit from a list instead of
   pasting an encounter UUID. All result pages are read, a single open visit is
   preselected, a failed lookup is shown separately from "no open visits", and
   visits can be refreshed or created in a new tab. Doctors see a note that an
   administrator attaches the answers. A new `GET /api/encounters` proxy
   forwards only `patient_id`, `limit` and `offset`. Covered by
   `frontend/tests/intake-visit-picker.test.tsx` (4 tests).
7. Login page (`frontend/app/login/page.tsx`, `login.module.css`): visual
   redesign with labelled inputs, a show/hide password toggle and a
   double-submit guard. The authentication request and error handling are
   unchanged. Review screenshots are in `.presentation-review/`.

Regression coverage was added for empty extraction, preservation of valid
extraction, and transmission of the output contract without mutating the
original request. No schema migration was needed. These are local uncommitted
changes; hosted CI and a rebuilt production image have not verified this diff.
Existing untracked `docs/project-report/` work was preserved.

Compatibility: public request/response schemas and authentication policy are
unchanged. Generation wording can change because the expected format is now
explicit. Reverting the source patches does not undo the persisted synthetic
records or generated provider usage. Original AI drafts and review feedback
remain in revision history; finalized documents are terminal. No database reset
or destructive rollback was performed.

## Verification evidence

- Initial backend audited offline suite: **1,441 passed**, one declared
  deselection; **14 isolation guards passed**.
- After the schema/intake fixes, full offline selection plus intake tests:
  **1,461 passed**, one declared deselection; **14 guards passed**.
- After the proposal vocabulary edit, focused final run: **93 passed**, 1,369
  deselected; **14 guards passed**. This focused result is not a second full-suite
  claim.
- Fresh frontend: **209 tests passed**, zero skipped; TypeScript and ESLint
  passed. After the invoice edit, TypeScript and ESLint passed again; its actual
  browser charges display was verified. No fresh production build was run.
- Changed backend files passed Ruff lint/format; `git diff --check` passed.
- Private request ledger: **148 recorded HTTP checks**, 146 matched their
  expected status. Two original unexpected results remain recorded: transient
  lexical 503 (successful retry retained) and a malformed decline request in the
  walkthrough script (correct request subsequently passed). These counts exclude
  browser requests and the proposal diagnostic, so they are not a claim that
  only two product failures occurred.
- **8 MCP checks** passed: discovery, six tools and a denied unauthorized read.

Re-verified on 26 November 2026 against the full uncommitted diff (fixes 1–7):

- `python run_offline_tests.py`: **1,442 passed**, one declared deselection;
  **14 isolation guards passed**.
- `tests/test_intake_questioning.py` (not in the offline manifest), run with the
  same offline environment and `--noconftest`: **19 passed**.
- Frontend: **213 tests passed** across 13 files; TypeScript and ESLint passed;
  `next build` succeeded. This is the first production build of this diff.
- Changed backend files passed Ruff lint and format checks; `git diff --check`
  passed.
- Database-backed pytest was not run: Docker was not running, so no disposable
  PostgreSQL was available. The protected port-5543 database was not used.

Private raw evidence is under `audit/presentation-walkthrough-20261123/`:
`checks.jsonl`, `resources.json`, `completed-interview.json`,
`completed-interview-after-fix.json`, `retrieval-*.json`, `mcp.json`,
`ai-report-before-approval.json`, `original-ai-draft-persisted.json`,
`final-reviewed-document.json`, `reviewed-patient-report.txt`,
`proposals-exception.json`, JUnit files, sanitized application logs and final
browser screenshots. The local harness is `audit/presentation_walkthrough.py`.

## Remaining defects and limits

1. **AI documentation completeness:** the first generated subjective section
   was entirely withheld, despite detailed intake. Regeneration recovered only
   part of it. The complete final note is manually reviewed and edited, not a
   demonstration of complete automatic clinical documentation.
2. **Retrieval relevance/no-match handling:** an asthma/cough query retrieved
   hypoglycemia, fall-prevention and opioid-monitoring passages and reported
   evidence found. The current synthetic corpus does not establish useful
   respiratory guidance. Do not present these as valid citations for this case.
3. **Pre-visit context:** the encounter UI did not send the completed intake
   session ID, so the summary labelled collected answers as unasked. The API
   supports explicitly selecting an intake session; the UI wiring remains open.
4. **Conflict semantics:** cough and wheeze extracted from one document were
   treated as divergent values of the generic `history` field. Concurrent
   symptoms alone are not conflicting clinical assertions.
5. **Summary grounding:** generated statements were shown in narrative while
   the separate claim list marked related statements unverified. Formatting and
   provenance delivery remain quality limitations, not a clean grounding pass.
6. **Safety-error presentation:** unknown/unsafe generated proposal kinds are
   rejected, but `ProposalSafetyError` still becomes a generic HTTP 500. The
   vocabulary fix reduces this observed cause; it is not a replacement for a
   future typed, user-readable generation-error response.
7. **Operational readiness:** `/api/v1/ready` remains 503 for the preserved
   unresolved historical usage reservations. They require genuine provider
   evidence before reconciliation; making another store was not used as a fix.
8. **Cold operation:** the first encounter generation took about two minutes
   while local models initialized. Later regeneration was faster. The retained
   final API uses existing cached models in offline mode to avoid network
   metadata lookups; this is not a measured cold-start performance certificate.
9. **Invoice dates:** the recorded issue date displays 22 November while the
   local walkthrough date is 23 November. Date-only server/India timezone
   semantics need review; no date implementation was changed in this task.

Fresh clean-host installation, production containers, hosted CI, bulk/load
testing, backup/restore, external delivery/calendar integration, live clinical
acceptance, knowledge ingestion mutation, every invalid-input branch and the
full guarded release-evaluation protocol were not rerun. Prior reports are not
counted as fresh results. Protected PostgreSQL 5543 was not used for setup,
migrations, tests or cleanup.

For tomorrow, present the working **AI-assisted, human-reviewed workflow** and
show the original revision beside the final edited note. Do not claim that this
case demonstrates complete autonomous or clinically validated reporting.
