# MF-25 frontend transport resilience

Implemented 3 November 2026. MF-25 only. MF-05 activation remains pending;
MF-06 live-model acceptance and MF-13/MF-14 were not started. Existing
uncommitted work was preserved. No production backend source, private
environment file, database schema, clinical prompt or evaluation threshold
was changed. No commits, deployments, storage resets or paid provider calls.

## Verified cause and resulting behavior

`backendFetch` previously returned native fetch with no explicit deadline.
Server reads and proxy helpers let transport exceptions escape. `apiGet` could
report a successful response with null data after failed JSON decoding.
`getCurrentUser` returned null for every non-success status, so an outage or
rate limit could incorrectly send a signed-in user to login. The login page
did not catch connection failures. Mutation keys already survived network
failures, but unreadable error bodies could use misleading fallback text.

One `TransportAttempt` now owns the composed abort signal, deadline timer and
stream lifecycle. Its `boundedFetch` function is shared by the browser and
server adapters. It starts the deadline before fetch dispatch and keeps it
until body completion or cancellation. It races the header wait even when a
fake/nonconforming fetch ignores abort. During body transfer it errors the
downstream and cancels the upstream reader on timeout or caller cancellation.
No permanent abort-promise handler is added per chunk. Downloads retain
backpressure and are not buffered into memory by the proxy.

Server adapters normalize only typed transport failures. Unexpected programming
exceptions continue to propagate. Raw transport messages, addresses, abort
reasons and exception causes are not copied into public errors or logs.

## Defaults and configuration

Server-only variables, in milliseconds:

- `BACKEND_READ_TIMEOUT_MS=15000`: server reads and backend login validation.
- `BACKEND_MUTATION_TIMEOUT_MS=240000`: JSON POST/PATCH/DELETE operations,
  including AI workflows. Four minutes allows a margin over ordinary bounded
  provider attempts and retrieval; it does not guarantee every workload fits.
- `BACKEND_UPLOAD_TIMEOUT_MS=240000`: outbound multipart upload and its response.
- `BACKEND_DOWNLOAD_TIMEOUT_MS=120000`: headers and streamed download body,
  including time waiting for the downstream consumer to read.

Server values must be decimal integers from 1 through 600,000. Invalid values
fail with a safe unavailable error; they never silently remove the deadline.

Public browser variables are build-time Next.js configuration:

- `NEXT_PUBLIC_REQUEST_TIMEOUT_MS=300000`: browser submissions and proposal
  refresh, including their response-body reads.
- `NEXT_PUBLIC_LOGIN_TIMEOUT_MS=30000`: browser sign-in and its response body.

Browser values must be positive integers at most 900,000. Keep browser budgets
above the corresponding backend-proxy budget so normal proxy failures can be
displayed. Review defaults for the deployment; no private `.env` was edited.
`frontend/.env.example` records all defaults.

These are network-transfer deadlines, not CPU/preemption guarantees. Browser
submission timing begins after local upload identity hashing. The server's
outbound deadline begins after inbound request text/multipart parsing. Those
local stages are not bounded by the outbound transport timer. The browser
network budget includes time waiting for Next.js to receive/parse its request;
other API clients still need platform-level incoming request limits. A slow
download exceeding its deadline fails even if its server remains healthy.

The tested runtime is Node 22.19.0 and Next.js 16.4.3. Native fetch, Response,
ReadableStream, AbortController and browser Web Streams support are required.
See [Node Web Streams](https://nodejs.org/api/webstreams.html). Existing upload
identity hashing still requires Web Crypto over HTTPS or localhost.

## Error and authentication contracts

Expected backend errors retain their status, standard JSON envelope and
Retry-After/Cache-Control headers. Valid backend error envelopes have string
`error_code`, `message`, `correlation_id` and optional `details`. Unexpected
debug fields or malformed/non-JSON upstream error objects are not relayed;
they become a safe invalid-response failure. This intentionally requires
review if the backend adds new error-envelope fields in the future.

New proxy-generated failures use the same envelope with reserved codes:

- `backend_unavailable`: 503, connection failure or invalid deadline configuration.
- `backend_timeout`: 504, deadline expiration.
- `backend_cancelled`: 499, caller cancellation. This is a documented nonstandard
  status for a still-readable proxy response; an already disconnected browser
  usually observes an abort instead.
- `backend_interrupted`: 502, failed response-body transfer.
- `backend_invalid_response`: 502, invalid JSON or unexpected response shape.

Synthetic transport errors use `correlation_id: frontend`, consistent with
existing frontend errors, and `details.source: next_transport`. For writes,
`details.outcome: unknown` and the message explicitly says the request may have
been saved. Transport error responses use `Cache-Control: no-store`. No raw
upstream exception is attached as an error cause. Existing application-level
errors are not reclassified as successful empty data.

`getCurrentUser` returns null only for a missing cookie or a confirmed 401/403
from `/users/me`. It cancels unused refusal bodies to dispose of the transport.
Other HTTP errors and transport failures throw a safe typed service error.
It validates the minimal successful user shape before allowing role-dependent
rendering. No cookie is deleted because a dependency is unavailable.

`apiGet` returns a failed `ApiResult` with status/error on a transport problem.
An unreadable 200 is an error, not successful null data. The root `app/error.tsx`
boundary provides a safe retry view for protected-layout/page failures without
redirecting to login or displaying server exception text. Server-rendered HTML
status/stream behavior remains controlled by Next.js; the JSON proxy mappings
above do not promise an HTML 503 after rendering has started. The parent
boundary placement follows the [Next.js error convention](https://nextjs.org/docs/app/api-reference/file-conventions/error).

Login applies the short read-class deadline to backend authentication. It
sets a cookie only after a readable successful token response. Outages or
malformed responses preserve any existing cookie. The browser consumes the
successful proxy body before navigation and displays a safe service failure
for transport problems. Confirmed credential errors keep their backend text.
The existing cookie lifetime is unchanged; MF-33 is outside this task.

## Mutations, cancellation and files

The shared hooks and direct proposal/workflow submitters now use bounded
browser fetch. Neither side retries mutations automatically. A timeout or
abort does not prove FastAPI stopped, rolled back, or stopped provider billing.
MF-05 provider deadlines and unknown-slot accounting are unchanged.

The existing IdempotentSubmitter retains the key for all proxy transport codes,
including cancelled HTTP 499, before applying ordinary 4xx disposition. Any
unreadable error body is also treated conservatively as uncertain. Readable
confirmed backend 4xx responses retain the previous resolution behavior.
Uncertain messages no longer fall back to wording that implies a failed save.
This is an intentional UI/compatibility change; four previous fallback-message
assertions were updated to require uncertainty, and retained-key assertions
were strengthened rather than removed.

Proposal rejection/modification text is kept in component memory after an
uncertain decision. Reopening that mode restores the last text so an unchanged
confirmation can reuse the same fingerprint/key. Confirmed outcomes clear that
draft. Nothing is stored in browser storage, cookies or logs. Existing safety
validation and clinician review rules remain. Changing the text still makes a
different submission; it is not silently replaced with the previous decision.

MF-04 safeguards remain: equivalent in-flight submissions join one dispatch;
different payloads receive different keys; uncertain entries are retained
without eviction, capped at eight; success permits a new logical submission;
file identity uses SHA-256 content hashing and fails closed when unavailable.
Recovery remains in-memory only. Reload/unmount/navigation discards it. An
old request is not recovered durably by this change, and cancelling a dialog
does not cancel already dispatched work.

GET route handlers pass their request signal where available. Caller aborts
are composed with deadlines, not overwritten. Every terminal transfer path
clears the timer and caller listener. Late responses after abort are cancelled.

Binary downloads pass the stream through. They preserve Content-Type and
Content-Disposition; compressed upstream Content-Length is not forwarded for
fetch's decoded bytes. Before a response starts, an upstream error can become
a JSON error. After headers/file bytes have started, a failure errors the
stream: no status replacement and no JSON appended to the file. Browsers may
retain a partial file and should retry the GET; no real-browser download UI
claim is made. Multipart forwarding continues to re-serialize FormData as
before; this task did not introduce streaming multipart parsing or larger
incoming upload limits.

## Changed files and verification

Core: `frontend/lib/{request-transport,transport-errors,client-transport,backend,
api,session,api-proxy,protected-proxy,idempotent-submission}.ts`.

Consumers: login route/page, root error boundary, both mutation hooks,
ClinicalProposals/DecisionDialog, WorkflowStartButton/WorkflowReviewActions,
and GET handlers for proposal reads, pre-visit summary reads, interview state/
history, file content and protected role probes (request-signal forwarding).
Public configuration: `frontend/.env.example`.

Tests: `transport.test.ts`, `transport-consumers.test.ts`,
`login-transport.test.tsx`, `transport-postgres.integration.test.ts`, updated
MF-04 direct/shared submission tests, and the MF-05 proxy fixture now using
the actual standard backend error envelope. Python:
`backend/tests/test_mf25_transport_integration.py`. No production Python file
was modified. Documentation: this guide and implementation-progress.md.

Final counts, source checksums and preservation assertions are recorded under
`audit/2026-11-03/mf25/`. The regular frontend suite deliberately skips the
environment-gated PostgreSQL scenario; it is run separately and passed under
the guarded integration harness. Controlled clocks/promises/streams cover
header/body timeouts, refused connections, aborts, unreadable JSON, cleanup,
partial file failures, sessions, MF-05 headers, stable retries and in-flight joins.

Final result: 209 frontend tests passed, one environment-gated case skipped
in that run and passed separately in the guarded Node/FastAPI/PostgreSQL
scenario. The Python guarded wrapper passed (1 selected, 2,455 deselected).
Type-checking, ESLint, production build, and Python Ruff lint/format passed.
Both runs preserved all initial 27,858 row hashes and schema definitions;
the final run also preserved its 27,860 pre-existing rows. There are no pending
failures in these checks. Deployment/browser/live-provider checks remain
untested as described below. Source hashes are in `source-manifest.json`.

The guarded scenario invokes the actual Next.js proxy and transport functions
in Node, over native HTTP to a loopback FastAPI server with real application
routes, authentication, services and PostgreSQL commits. Only Next's cookie
access and the deliberate post-commit response-body loss are injected. SQL
verifies one patient and one creation audit after a same-key replay. The full
application lifespan is deliberately omitted to avoid startup schema setup;
the existing guarded target is admitted before running the test. This is not
a deployed Next.js/browser end-to-end test. Both initial and final guarded
runs passed; schema/data snapshots cover their preservation checks.

Commands from `frontend`:

```powershell
npm.cmd test -- --pool=threads --maxWorkers=2 --reporter=junit --outputFile=../audit/2026-11-03/mf25/final-frontend-tests-v2.xml
npm.cmd run type-check
npm.cmd run lint
npm.cmd run build
```

From `backend`, only against the admitted existing isolated target:

```powershell
.venv/Scripts/python.exe -m phase12_e2e.run --isolated-acceptance --suite regression --match mf25_transport --evidence-dir ../audit/2026-11-03/mf25/final-guarded-transport
.venv/Scripts/ruff.exe check tests/test_mf25_transport_integration.py
.venv/Scripts/ruff.exe format --check tests/test_mf25_transport_integration.py
```

Do not overwrite historical evidence directories when repeating these commands.
The isolated acceptance container is stopped afterward with its history/volume
retained. The damaged original and active development databases were not test
targets. Build-rewritten next-env.d.ts imports are restored to their prior
development paths. Existing Vite/Starlette deprecation warnings remain.

Remaining acceptance: deployed reverse-proxy deadlines, genuine browser/network
disconnections and download UX, incoming platform limits, and workload-specific
deadline tuning. No full backend/security rerun, capacity benchmark, provider
cancellation proof or live-model acceptance is claimed. MF-05 activation still
requires its private configuration, explicit quota-file initialization and
approved restart. Stop after MF-25.
