# API contract checks and browser E2E tests (AUD-031)

Two layers keep the frontend honest about the backend it talks to:

| Layer | Command | What fails it | Runs in CI |
| --- | --- | --- | --- |
| API contract | `npm run contract:check` | the backend's OpenAPI document no longer matches the committed copy, or a hand-written UI type in `lib/types.ts` no longer fits it | `frontend quality` job |
| Route contract | `npm test` (`tests/contract/backend-routes.test.ts`) | the frontend calls a backend path, method or query parameter the OpenAPI document does not declare | `frontend quality` job |
| Browser E2E | `npm run e2e` | a core journey breaks in a real browser against a real API and database | `fresh isolated acceptance` job |

All commands run from `frontend/`.

## API contract

Files:

- `lib/api-schema.json` - the backend's OpenAPI document, exported offline by
  `scripts/export_openapi.py` (it builds the FastAPI app with `create_app()` and
  never enters the lifespan, so no database, model or provider is touched; any
  socket connection attempt aborts the export).
- `lib/api-schema.d.ts` - TypeScript generated from it with `openapi-typescript`.
- `lib/contract-checks.ts` - compile-time assertions that each hand-written type
  in `lib/types.ts` (and `CurrentUser` in `lib/session.ts`) agrees with its
  backend schema, and that the endpoints the UI reads still return those schemas.

What "agrees" means, per field:

- every field the UI declares exists in the backend schema;
- every value the backend may send is accepted by the UI type (response fields
  are treated as always present, because FastAPI serializes defaults too);
- for scalars and enums the UI type is not wider either, so status, category
  and verdict vocabularies are exactly the backend's;
- request bodies the UI builds (`InvoiceLineInput`, `PreVisitSummaryRequest`,
  `ProposalDecisionRequest`, `ClinicalProposalGenerateRequest`) are accepted by
  the backend request schema, required fields included.

A failure names the field or value, for example
`Type '{ mismatched: "status"; }' does not satisfy the constraint 'true'`.

Workflow when the backend changes a response or request model:

```bash
npm run contract:generate   # rewrite lib/api-schema.json and lib/api-schema.d.ts
npm run contract:check      # regenerate into a temp dir, compare, then type-check
```

Review the diff of `lib/api-schema.json`, then adjust `lib/types.ts` only where
the UI reads a changed shape. CI fails until the committed contract matches the
backend; the regenerated files are uploaded with the `frontend` CI artifact
(`reports/ci/contract/`) so the drift can be inspected.

The export uses the backend virtualenv (`backend/.venv`), or `MEDIFLOW_PYTHON`,
or `python3`/`python` on PATH (CI installs the backend first).

### Known backend schema gaps

Two fields carry a fixed vocabulary that the OpenAPI document does not publish,
because the backend types them as plain strings. The UI narrows them, and
`contract-checks.ts` records each narrowing so it fails once the backend
publishes the enum (and the exception can be deleted):

- `PatientPublic.sex` is `str` with a field validator (`app/schemas/patient.py`);
  the intake `Demographics` and `PatientDemographicsSummary` already use `Sex`.
- `IntakeState.field_provenance` is `dict[str, str]`; its values are documented
  as `model_extracted` / `verbatim_answer` (`app/schemas/patient_intake.py`).

## Browser E2E

### Prerequisites

- Docker running (the suite starts its own PostgreSQL container).
- The backend virtualenv in `backend/.venv` (or `MEDIFLOW_PYTHON`), with the
  pinned PostgreSQL image available locally:
  `docker pull postgres@sha256:cf78e76683b9ca8c5733cbbdce6c9262b45b6767934dd0a95e671f9a0fc20685`.
- `npm ci` and the Playwright browser once: `npx playwright install chromium`.

### Running

```bash
npm run e2e                                  # next dev frontend (fast, in place)
npm run e2e -- --frontend production         # standalone production build in a temp copy
npm run e2e -- -- e2e/billing.spec.ts        # arguments after a second -- go to Playwright
npm run e2e -- --evidence-dir ../reports/e2e # where logs and the JUnit report go
```

`npm run e2e` runs `scripts/e2e_stack.py`, which:

1. creates a new memory-backed PostgreSQL container on a free high port with the
   backend's `EphemeralEnvironment` harness (labelled, identity-checked removal);
2. runs `alembic upgrade head` and `python -m app.db.setup_checkpoints` on it;
3. creates one administrator and one doctor with passwords generated for the
   run - they live only in the stack process and its children's environment,
   are never printed or written, and are redacted from every log;
4. starts the API with uvicorn and the frontend (`next dev`, which writes only
   `.next/dev`, or a production build in a temporary copy of `frontend/`, so the
   build in `frontend/.next` is never touched);
5. runs Playwright, then stops every process, removes the container and the
   temporary directories - also after a failure or Ctrl+C.

Every backend process runs in an empty temporary directory, so `backend/.env`
is never read, and every database setting (`DATABASE_URL`,
`MIGRATION_DATABASE_URL`) points at the new container. The frontend's
`BACKEND_API_URL` points at the new API.

AI features: the API runs with `APP_ENV=test`, so every model call is answered
by the deterministic `FakeLlmClient` (no provider key is set and none is
contacted). Elasticsearch, Qdrant and the local embedding models are not part
of the stack (they point at a closed port), so the AI journeys are covered up to
the typed errors the UI shows: the documentation draft and knowledge search
stop at "Qdrant and Elasticsearch are unavailable." and workflow suggestions at
the provider error the fake returns for an unscripted prompt. The successful
draft-and-approve path is covered at API level by the backend's connected
acceptance suite (`phase12_e2e/test_connected.py`), which provisions its own
search services and models; it is not yet driven through the browser.

Traces are off by default because they record typed text, including the
generated passwords; `E2E_TRACE=1` keeps a trace for failing tests.

Output: `frontend/test-results/e2e-stack/` (server logs, `e2e.xml`) and
`frontend/test-results/e2e/` (failure screenshots). Both are git-ignored.

### Journeys covered

| Spec | Journey |
| --- | --- |
| `auth.spec.ts` | signed-out redirect to sign-in; unknown account refused; administrator signs in and out (the workspace is closed again afterwards); doctor signs in without administrator navigation |
| `clinical-journey.spec.ts` | administrator adds a patient; opens an encounter for the doctor with the patient and doctor search pickers; records the intake; the doctor finds and opens the encounter; the doctor's AI documentation draft and AI workflow suggestions stop at their typed errors (`knowledge_backend_unavailable` 503, `llm_provider_failed` 502) and nothing is persisted |
| `billing.spec.ts` | administrator creates a draft invoice, issues it, records a part payment and the balance until it is paid |
| `appointments.spec.ts` | administrator schedules an appointment with the pickers, backs out of the cancel dialog once, then cancels it |
| `knowledge.spec.ts` | the knowledge search page loads; a search with no index returns `knowledge_backend_unavailable` and shows it in the page's error banner |
| `security.spec.ts` | the login page has a nonce-based Content-Security-Policy and a fresh nonce per request; a cross-site POST to `/api/patients` (even with a session cookie) and a POST without Origin are refused with 403 |
| `csp-guard.spec.ts` | self-test: the automatic fixture that fails any test on a CSP violation really detects one |

Every test also fails if the browser reports a Content-Security-Policy
violation on any page it visited (`e2e/fixtures.ts`).

### In CI

The `fresh isolated acceptance` job installs Chromium with
`npx playwright install --with-deps chromium` and runs
`npm run e2e -- --frontend production --evidence-dir ../reports/ci/e2e`; the JUnit
result is gated with `scripts/engineering_gates.py junit` like the other suites.
