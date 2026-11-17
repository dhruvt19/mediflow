# MF-05 inbound quotas and provider usage controls

Implemented 3 November 2026. This is a single-host, multi-worker control layer,
not certification for a production healthcare deployment. No paid provider
calls, application database migrations, resets, commits or deployments ran.

## Verified finding and implementation

The API had payload bounds and authenticated routes, but no inbound quota.
Every OpenAI-compatible HTTP attempt could dispatch without shared budgets or
concurrency admission. Structured-output retries already had a three-attempt
ceiling, but each attempt lacked accounting. Normal agent generation, intake
extraction/question wording, proposal generation, pre-visit summaries and
documentation use the same adapter. The opt-in live evaluation factory also
uses that adapter. No application streaming/background provider implementation
or second direct provider HTTP path was found.

`TrafficControls` owns durable admission/accounting. The ASGI middleware owns
ingress identity and limits. The existing provider adapter acquires admission
immediately before each dispatch. Established service/repository boundaries
remain. Standard-library SQLite and HMAC are used; no new dependency or Redis
service is required. This separate control file is not part of PostgreSQL or
LangGraph schema history.

SQLite rollback-journal mode (`DELETE`), `synchronous=EXTRA`, and `BEGIN IMMEDIATE` serialize the admission transaction across
workers on the same host. Every worker must use the same persistent local
file, secret, limits, and system clock. Network filesystems and separate
per-container copies are unsupported. A multi-host deployment requires a
different shared enforcement backend before rollout. See the primary
[SQLite transaction documentation](https://sqlite.org/lang_transaction.html).
The installed SQLite is 3.43.1. WAL is deliberately refused because it is in
the affected range for the [documented WAL-reset bug](https://sqlite.org/wal.html#the_wal_reset_bug).
No Python runtime upgrade or conversion of an existing file is required; the
new operator-initialized store uses rollback journaling from creation.

## Default policy and exact units

- Login: 10 attempts per client address per fixed UTC minute. Both existing
  and nonexistent account submissions count, without inspecting the body or
  querying account existence. A bearer token cannot change this login identity.
- Other ingress: 300 requests per authenticated JWT subject per UTC minute;
  anonymous/invalid-token requests share the socket-derived address quota.
  Normal database-backed authentication and authorization still run afterward.
- AI route groups: 20 POST requests per subject per UTC minute for workflows,
  pre-visit summaries, clinical proposals and patient intake. This deliberately
  includes non-generating POSTs within those groups, such as decisions. All
  paths also consume the general ingress quota. GETs do not consume AI quotas.
- Provider: 100 attempts per user/operator per UTC day, 1,000 globally per day.
  Each attempted dispatch costs one call credit. The period starts at midnight
  UTC, not at the first request or local midnight. Every retry is a new attempt.
- Provider concurrency: four global slots, two per user/operator. Admission
  checks both concurrency and both daily budgets in one transaction. Rejection
  rolls back every tentative counter change and inserts no lease.
- Provider text input: at most 64,000 UTF-8 bytes across the two prompt strings.
  Oversized input fails before a reservation or dispatch. This is a byte limit,
  not a model tokenizer or entire serialized HTTP-envelope limit.
- Provider output request: `max_tokens=4096`. Provider-specific support and
  enforcement remain a provider acceptance requirement; the code never omits
  the cap to work around an incompatible provider. The configured Gemini
  [OpenAI-compatible API](https://ai.google.dev/gemini-api/docs/openai/) is the
  current integration. Other providers/models need their own acceptance.
- Structured-output retry ceiling remains three. A local quota refusal is
  not retryable within that loop.

These are request quotas and capacity limits, not a token budget or a currency
budget. No pricing table, estimated dollar counter or guaranteed spending cap
is implemented or claimed. Provider/account-side monetary controls are still
needed for an independent financial ceiling. Reported token usage continues
through existing result/telemetry fields; it does not refund call credits.

Limits live in `Settings`; all corresponding variable names/defaults are in
`backend/.env.example`. The largest counter table is 100,000 active identity/
window rows, configurable up to 1,000,000. New identities fail closed with 503
at capacity; existing counters can still be used. Expired counters are removed
transactionally on subsequent store operations. Provider leases have a bounded
count (global concurrency) and persist until resolved, even across UTC rollover.
No request history, prompt, response, clinical field, raw IP, JWT or user ID is
stored in this file. Counter subjects use HMAC-SHA256. Random lease IDs are
operator handles. A stored key tag prevents workers with a mismatched secret
from silently allocating separate budgets.

## Failure, replay and recovery semantics

Ingress limits count every admitted HTTP attempt, including idempotent
replays, invalid business input and unauthorized attempts. They protect HTTP
work independently of provider accounting. Existing idempotency authorization,
reservation, response replay and uniqueness rules remain authoritative.
Successful replays do not execute the operation and therefore acquire no new
provider credit or lease. Concurrent duplicates serialize at the existing
PostgreSQL reservation before provider dispatch.

This does not promise exactly-once execution at the external provider. If a
completed provider call is followed by an application rollback/crash before its
result commits, a later retry may require another charged provider attempt.
No provider result cache or external idempotency guarantee is invented here.
Provider admission is per attempt, not an up-front reservation for an entire
multi-call workflow. Earlier admitted calls can have completed before a later
attempt is refused; their credits remain consumed while application writes
roll back. No dispatch occurs for an ingress rejection or a rejected provider
attempt. This is not an all-or-nothing transaction over external computation.

Each provider reservation commits before HTTP dispatch and is deliberately
independent of the application transaction. The call credit is never refunded:
success, missing/invalid usage, malformed content, complete 4xx/5xx responses,
timeouts, transport failures, local crashes and later application rollbacks all
retain the credit. This is intentionally conservative and can underutilize a
budget if the process dies before sending its reserved attempt.

A complete HTTP response releases its concurrency slot. A timeout, interrupted
read, uncertain transport outcome or crash retains it. Lease expiry (default
300 seconds) identifies stale work for readiness/operator review; it does not
prove the provider stopped and never automatically releases capacity. Even a
new UTC day does not erase unresolved slots. Readiness returns 503 for uncertain
or expired leases. A live nonexpired lease alone is not a readiness failure.

If the store is missing, malformed, locked beyond its two-second lock wait,
unwritable, over capacity, or has a mismatched key, protected admissions fail
closed. Initialization is explicit and refuses any existing file. Runtime
and restarts never create a missing file or repair a partial file. No automatic
reset, eviction of active counters, refund or retry loop defeats enforcement.

429/503 include `Retry-After` and `Cache-Control: no-store`. Budget exhaustion
uses the UTC window boundary; concurrency uses a 60-second retry suggestion,
which is not a promise that an unresolved call will have ended. Oversized
provider input returns 413. Error bodies retain the existing safe envelope and
correlation ID. Workflow start/review/regeneration preserve these typed errors
rather than translating them to generic workflow failures. Normal request
session closure rolls back application records, audit writes and checkpoints.

The JSON mutation/query/upload proxies, binary proxy and login handler relay
`Retry-After`. API CORS exposes the header. Health and usage readiness bypass
limiting. Normal test mode disables controls for unrelated offline suites;
MF-05 tests explicitly enable them. Staging/production cannot disable them.
Bare HTTP provider dispatch without controls is refused, including a live
evaluation accidentally using test-mode defaults. An explicitly injected test
HTTP transport remains the offline adapter-test seam; never run real provider
work under a test configuration.

## Proxy trust and deployment activation

Uvicorn must run with `--no-proxy-headers`. Otherwise its own proxy middleware
can rewrite the socket address before application policy sees it. The application
cannot reconstruct the original peer after that rewrite.

`TRAFFIC_TRUSTED_PROXIES` defaults to an empty JSON list. Forwarded headers are
ignored unless the immediate socket peer belongs to an explicitly configured
network. The application walks `X-Forwarded-For` from right to left, stops at the
first untrusted hop, and rejects malformed/oversized chains by using the peer.
Do not trust arbitrary public networks. Trusted proxies must append/replace
client-address information correctly. The current Next.js proxy does not pass
browser-supplied forwarding headers. Without a separately reviewed trusted
edge integration, proxied login requests consequently share the Next.js socket
address quota. This conservative behavior can throttle users behind that proxy.

The implementation task did not activate the development API. Local activation
was subsequently completed on 3 November 2026; see
[local activation evidence](mf05-local-activation.md). The following procedure
remains applicable to a new installation and must not be used to reinitialize
the existing local store:

1. Supply a new private random `TRAFFIC_KEY_SECRET` of at least 32 characters
   using the deployment's secret management. Keep it stable across workers.
   Do not put it in tracked files or command history. No existing `.env` was
   overwritten or populated with new secrets by this task.
2. Set `TRAFFIC_STORE_PATH` to a persistent **absolute local-disk path** in
   staging/production. Restrict directory/file ACLs to the service operator.
   The relative development default is ignored by Git under `backend/.runtime`.
3. From `backend`, with that configuration, initialize only the new quota file:
   `python -m app.usage_controls initialize`. Existing files are refused. A
   failed partial initialization requires operator inspection, not a reset.
4. Restart the API with `--no-proxy-headers` and the same settings for all
   workers. Check `/api/v1/health` and `/api/v1/ready`. Neither reveals secrets.
5. Keep the quota file and any hot rollback journal on persistent storage across process/container
   replacement. Back it up using SQLite's backup mechanism or a quiesced cold
   snapshot; do not copy a live main file independently of its journal. Losing/restoring old
   quota state can weaken a day's limits. Quiesce admissions and reconcile
   provider work before any restore or secret rotation; never initialize a
   replacement just to clear limits.

To inspect stale work, use `python -m app.usage_controls status`. After checking
the provider/account records and independently confirming that a specific call
is terminal, use:

```powershell
python -m app.usage_controls reconcile --lease-id LEASE_ID --confirm-provider-terminal
```

This local trusted-operator command releases only an uncertain/expired slot.
It never refunds the daily call credit. If termination cannot be established,
leave the slot blocked. No public reconciliation endpoint exists. Clock changes,
machine loss, provider billing/termination ambiguity and multi-host enforcement
need operational review; this is not a cancellation or total-deadline redesign.

## Changed files and verification

Backend: `core/traffic.py`, `core/traffic_middleware.py`, `core/config.py`,
`core/exceptions.py`, `main.py`, `api/v1/endpoints/health.py`, `llm/client.py`,
`evaluation/live_llm.py`, `services/workflow_orchestration_service.py`, and
`usage_controls.py`. Tests: `test_traffic_controls.py`,
`test_traffic_integration.py`, and the updated provider fixture in
`test_llm_client.py`. Frontend: `lib/api-proxy.ts`, login route and
`tests/quota-proxy.test.ts`. Configuration/docs: `.gitignore`,
`backend/.env.example`, README, closeout guide, this guide and progress record.
Earlier uncommitted changes are retained.

Evidence is under `audit/2026-11-03/mf05/`. See `verification-summary.json`
for final suite counts and schema/data preservation assertions. Focused runs
are explicitly recorded as filtered selections, not full project acceptance.
All provider transport checks use HTTPX MockTransport or the existing fake
model; no paid calls were used to establish these results. Initial failed
iterations included new configuration requirements in one provider fixture and
a new clock-rollover test that incorrectly moved its clock backward. An abrupt
worker-exit probe also exceeded its 30-second bound while spawning the complete
test module on Windows; it now uses a minimal child with the same time bound
and the same durable-credit/slot assertions. Those
fixtures were corrected without removing assertions or relaxing enforcement.

Reproduction commands from `backend` (start only the already admitted isolated
acceptance container and run database suites sequentially):

```powershell
.venv/Scripts/python.exe -m phase12_e2e.run --isolated-acceptance --suite regression --match traffic_integration --evidence-dir ../audit/2026-11-03/mf05/final-rollback-controls
.venv/Scripts/python.exe -m phase12_e2e.run --isolated-acceptance --suite security --evidence-dir ../audit/2026-11-03/mf05/security
.venv/Scripts/python.exe -m phase12_e2e.run --isolated-acceptance --suite connected --evidence-dir ../audit/2026-11-03/mf05/connected
```

Use a new evidence directory when repeating a historical run. Additional
filtered regressions used `traffic or llm_client or idempotency or test_auth or
operational_observability or startup_cleanup or provider_credential_boundary`
and `traffic or orchestration_workflow or workflow_phase7`, recorded in their
respective `selection.json` files. They overlap; do not add suite totals.

The separate final unit run used:

```powershell
$env:APP_ENV='test'
.venv/Scripts/python.exe -m pytest --noconftest -p no:cacheprovider tests/test_traffic_controls.py tests/test_llm_client.py -q --tb=short --junitxml=../audit/2026-11-03/mf05/final-rollback-unit-v3.xml
```

From `frontend`: `npm.cmd run type-check`, `npm.cmd run lint`, `npm.cmd run
build`, and `npm.cmd test -- --pool=threads --maxWorkers=2 --reporter=junit
--outputFile=../audit/2026-11-03/mf05/frontend-tests.xml`. Ruff lint/format
checks cover all 13 changed/new backend source and test files; Pylint error
checks cover the control store, middleware, operator command, provider adapter,
health endpoints and orchestration service. Build-rewritten `next-env.d.ts`
imports were restored to their prior development paths. From the repository
root, `backend/.venv/Scripts/python.exe audit/2026-11-03/mf05/verify_results.py`
rechecks evidence without connecting to any database.

Remaining acceptance: deploy/activate with reviewed limits and ACLs; validate
the real edge/client identity topology, provider token-cap semantics and billing
controls under separate authorization; assess throughput/storage durability on
the deployment host. No browser UAT, load test, live-provider acceptance or
full unfiltered backend regression is claimed by this task. Next task: MF-25
request timeout/cancellation handling, retaining conservative lease semantics.
