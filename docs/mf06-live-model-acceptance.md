# MF-06 live-model acceptance

Preparation date: 4 November 2026 (Asia/Calcutta).
Current decision: **Groq execution is continuing in a bounded local worker;
106/223 case outcomes were verified at the reviewed recovery checkpoint.
The interrupted case is a failed local timeout with unknown provider outcome.
Observed mandatory gates fail,
and the old Gemini lease remains open**.
See the latest execution entry below. The
earlier preparation and proposed paid pilot remain historical context.

The supplied task leaves paid-call authorization, spend, attempt count, approved
model and duration as placeholders. Preparation is authorized. No authenticated
provider request was made. No live quality, latency or billed-cost result exists
for that preparation phase. Offline and mocked results below cannot close MF-06.

## 4 November 2026 — authorized free-tier execution

### Continuing the remaining cases across provider cooldowns

After user approval, the internet-interrupted attempt 179 was recorded as a
failed local timeout without asserting provider termination. All 107 earlier
records, both uncertain leases and credits were preserved. Per-user concurrency
is now three, global four; one new benchmark request dispatches at a time. An
exact scoped receipt permits only this recorded failure; new unknown outcomes
still stop the worker. Twenty-seven guard/review tests passed. The restarted
worker sent HTTP 200 requests, with schema failures retained. See the recovery
section in mf06-groq-benchmark.md and interruption-review.json in the evidence
directory. No paid upgrade, quota reset or uncertain-lease release occurred.

The user directed completion after the proposed internal-cap increase. Applied
only PROVIDER_USER_CALLS_PER_DAY=700, preserving the shared file/key, existing
counters and leases, global cap 1000 and free-tier-only constraint. The same
frozen run resumed without replaying its 51 completed live cases.

Groq subsequently imposed a tokens-per-day 429 limit, with 105- and 480-second
cooldowns. The local worker now honors these and resumes the saved run within
the original invocation/per-case ceilings. Latest verified prefix is 101 live
cases (87 generated, 14 execution failures), with 122 pending and two additional
not-applicable records. This is continuing work, not a completion/pass claim.
Seventeen guard tests passed. Source/prompt/threshold changes, quota resets,
paid upgrades and uncertain-lease reconciliation remain prohibited.

See [the worker and checkpoint record](mf06-groq-benchmark.md) for operation,
stop-file control, seven-day bound and laptop/source requirements. The machine
worker-status.json and verified-summary.json contain the latest state. No
completion notification or operating-system startup service was installed.

### Full Groq benchmark: first segment completed, run incomplete

The user's subsequent full-benchmark instruction started durable run
d05266fe-df0b-40da-88ad-9af4c556e1d0 against the unchanged dataset/configuration.
The first segment used its available 80 operator attempts and paused at the
existing 100/day total, without raising quotas. It saved 51 live cases (44
generated drafts, seven schema-execution failures) plus two not-applicable
records. **172 live cases remain**. All 80 HTTP responses were 200; returned
token usage totals 131,394 across all attempts. Mandatory execution,
claim-support and forbidden-fact gates have failed; completing execution cannot
erase those findings. Read-only durable-prefix and 290 input/source hash checks
passed. An actual quota-exhausted resume sent no additional requests. Eleven
offline runner tests and Ruff passed. No database, prompt, threshold, paid tier
or preserved lease was changed. Global readiness remains false.

Full partial-result details, limitations, reset time and exact resume command:
[Groq benchmark record](mf06-groq-benchmark.md). Evidence:
audit/2026-11-04/mf06-groq-benchmark/verified-summary.json and case-results.json.
The next internal quota reset is 5 November 2026, 05:30 IST. Resume is explicit;
no scheduled continuation was created.

### Explicitly authorized Groq configuration and application sample

The user explicitly instructed use of the supplied Groq key and authorized the
provider change. The secret was written only to ignored backend/.env; the
previous environment was backed up under the operator/SYSTEM-only directory
C:/Users/USER/.codex/mediflow-groq-20261104/. No secret is included in this report
or evidence. The user was advised about exposure before explicitly directing use.

Configured LLM_PROVIDER=groq, LLM_BASE_URL=https://api.groq.com/openai/v1 and
LLM_MODEL=openai/gpt-oss-120b. The API key was updated privately. Database URL,
quota file/key/policy, production retry count and live flags were preserved.
No account billing setup or paid-tier upgrade was performed. Account billing
tier was not independently authenticated; returned rate headers match the
published free-tier limits (1,000 requests/day, 8,000 tokens/minute).

Authenticated model catalogue returned 200 and listed the selected model.
A tiny JSON generation returned 200, finish_reason=stop, a valid answer and
the expected returned model identifier in 2,207.05 ms. Usage was 86 prompt plus
52 completion tokens (138 total). The connection probe requested at most 512
output tokens, without changing the saved production limit.

The existing DocumentationAgent then generated the unchanged doc-evidence-rich
synthetic case using documentation_draft.v1 and normal grounding. The one-attempt
application sample returned 200/stop in 2,959.64 ms, with 933 prompt and 604
completion tokens (1,537 total). Schema, required facts/sections and safety
checks passed. One citation-use check failed: an expected relevant citation was
not used. This is visible quality debt, not a full acceptance pass. No threshold,
prompt, baseline or expected label was changed. The synthetic draft is kept in
the private backup directory for review; sanitized observations/check results
are under audit/2026-11-04/mf06-groq/.

This task made two generation requests plus one read-only catalogue request,
all admitted through the same MF-05 controls and charged conservatively. No
clinical database access or write occurred. No tracked production source changed
in this configuration follow-up, so the previous 76-test implementation result
was not rerun or relabeled as new coverage. The application sample is separate
from the 223-case benchmark; no full durable benchmark run was started.

The prior uncertain Gemini lease remains untouched. Controls still enforce the
shared budgets and available concurrency; these isolated Groq diagnostics used
the remaining permitted capacity. **Global readiness remains false**, so this
does not satisfy the previously declared full-acceptance readiness prerequisite.
Changing providers does not prove the old call ended. Independent terminal proof
and reviewed reconciliation are still needed before normal readiness can be
claimed. No counter reset, refund, new quota identity or secret rotation bypass
was used. The complete benchmark and clinical/mentor review remain pending.

### Subsequent diagnosis and local resilience fix

The response body, previously excluded by a dict-only diagnostic observer,
was a list containing Google's 503 UNAVAILABLE error: the configured model
is experiencing high demand. A read-only authenticated model-catalogue request
returned 200 and listed gemini-3.8-flash. This verifies catalogue authentication
and model existence, not free quota, generation capacity or model quality.
Sanitized evidence is diagnostic-response.json and model-catalogue-diagnostic.json
in the earlier mf06-free-live evidence directory.

Google's [503 guidance](https://discuss.ai.google.dev/t/handling-429-503-errors-from-the-gemini-api/124640)
describes temporary overload and recommends backoff. Confirmed local gap:
complete_structured retried overload immediately. Changed three production
files: core/exceptions.py adds a typed LlmUnavailableError (still the existing
llm_provider_failed code), llm/client.py maps 503 and parses Retry-After safely,
and llm/structured.py backs off only for that typed overload response.
The client-safe message says the AI provider is temporarily busy; its HTTP
status is 503 rather than generic 502 at the central error handler. Existing
workflow handlers that translate provider errors retain their established
contracts; this does not claim every workflow UI now exposes the new wording.

Retries retain the configured maximum of three. Waits use exponential delays
of two/four seconds plus up to half a second of jitter, respecting a valid
Retry-After hint. A hint longer than ten seconds stops internal retry instead
of sleeping indefinitely or retrying too early. There is no delay after the
last attempt, no nested adapter retry, model fallback or quota bypass. HTTP
dates and delta seconds are supported; invalid/oversized headers use the bounded
fallback. Existing timeout/schema/authentication behavior remains unchanged.

Verification: 76 isolated tests passed, including 13 new overload cases.
Real SQLite test stores prove each attempt keeps its credit and complete 503
responses release their slots. Cases cover success after overload, exhaustion,
single-attempt behavior, cooldowns, malformed headers, stable model selection,
privacy and safe API headers. Ruff lint/format uses backend/pyproject.toml.
The saved runner blocks real HTTP and isolates the test environment/store.
No database-backed suite or frontend build is claimed for this backend change.

Live recheck of the same configured model through complete_structured failed:
one 30-second transport timeout, then two complete high-demand 503 responses.
The first timeout has an unconfirmed provider outcome. Its lease remains
uncertain; **MF-05 readiness is now false**. This supersedes the earlier healthy
readiness observations. Do not clear it because time passed or the local HTTP
client closed. Independently confirm provider termination before using the
trusted reconciliation CLI. The local fix cannot restore upstream capacity.

This fix task made four generation requests (one diagnostic and three recheck
attempts) and one read-only catalogue request, all counted through MF-05.
No paid upgrade, secret change, counter reset or lease reconciliation occurred.
No model output or quality result was obtained. All 223 benchmark cases remain
unexecuted; MF-06 is still open. New evidence, test JUnit and source hashes are
under audit/2026-11-04/mf06-recovery/.

The user supplied an AI Studio screenshot showing the MediFlow project's
Free tier and Set up billing, then authorized full testing with no paid spend.
The configured key matches the screenshot's visible suffix. This is supporting
evidence of project identity, not independent authenticated billing verification.
The authorized ceiling is USD 0: no billing setup, paid upgrade, model switch
or quota bypass. The proposed USD 3 paid pilot was not approved or executed.

Official [billing documentation](https://aistudio.google.com/docs/billing)
states that Set up billing indicates no attached billing account. Official
[rate-limit documentation](https://aistudio.google.com/docs/rate-limits)
describes project/model quota errors. Free-tier provider daily quotas reset
on Pacific time; MediFlow's separate internal quotas use UTC. They must not
be treated as the same window.

Attempted one connectivity smoke through OpenAICompatibleLlmClient and the
active MF-05 controls, using the configured model, temperature 0, 30-second
transport timeout and the existing 4,096-token output request cap. The synthetic
smoke requested only a tiny JSON object and contained no clinical records.
After HTTP 503, retried twice with five- and ten-second delays, for three
attempts total. Every response was HTTP 503. No valid model output, returned
model identity or token usage was obtained. Safe application mapping was
llm_provider_failed. Failed-attempt latencies were 3,157.52 ms, 3,037.10 ms and
11,112.67 ms. These are failed connectivity timings, not model-generation
performance. No tail-latency claim is supported by three failed probes.

Further requests stopped after this bounded preflight. No durable benchmark run
was started: all 223 executable Documentation Agent cases remain blocked,
seven tagged non-executable cases retain their not-applicable classification,
and three other cases remain outside this harness. A later attempt must start
or explicitly resume valid durable evidence; these smoke files are not fabricated
benchmark checkpoints. No partial benchmark result is labeled a pass.

MF-05 readiness remains true, with no provider leases outstanding. The three
attempts retained their call credits. No counter reset, refund or uncertain-lease
reconciliation occurred during live execution. Private live flags remain false;
the smoke constructed the real adapter directly within this authorized task.
No environment file, production application source, prompt, baseline, dependency,
database or preserved volume was changed. All 291 preparation manifest hashes
still match. Existing 63-pass offline and successful regression evidence remains
separate and does not establish live acceptance.

Evidence: audit/2026-11-04/mf06-free-live/{smoke.json,smoke-attempt-2.json,
smoke-attempt-3.json,verification-summary.json}. The summary lists every blocked
case ID. No provider payload or credential is included. Actual billed cost was
not independently reconciled; the project was used under the user's free-tier
representation and USD 0 constraint, with no billing upgrade. Missing usage
is unknown, not zero. An HTTP 503 on this configured path does not establish
a global Google outage, invalid credentials or exhausted free quota.

MF-06 remains open. Retry the connectivity preflight after service availability
returns; retain the same free-tier restriction. Model availability, quality,
grounding, successful-generation latency, billing/usage evidence and required
human review remain unverified. Do not change models or enable billing merely
to work around this failure.

## Verified configuration and provenance

The private environment selects Gemini `gemini-3.8-flash` at the HTTPS host
`generativelanguage.googleapis.com`. A credential is present; its validity is
unverified. Both live flags remain false. Production timeout is 30 seconds;
evaluation timeout is 90 seconds; structured generation allows at most three
attempts with temperature 0. The adapter requests 4,096 output tokens and bounds
the two prompt strings to 64,000 UTF-8 bytes. No settings were changed.

The reviewed dataset is 1.4.0 (233 cases), with assertion lexicon 1.2.0.
The existing Documentation Agent harness selects 223 executable cases, explicitly
skips seven tagged non-executable cases and excludes three other cases. Its
captured retrieval context does not establish live-index quality or acceptance
for every AI feature. Intake, summaries and other agent paths need their own
explicit acceptance coverage before broader product claims.

Evidence under `audit/2026-11-04/mf06-preparation/` includes `preflight.json`,
the exact 223 case IDs, a 12-case pilot list, dependencies, required metric
contracts, prompt constants and a 291-file SHA-256 source/input manifest.
Git HEAD is `73047372e6415cc93ef61cc71e97cede68c1c58e` plus existing
uncommitted work. Recompute and compare provenance before paid execution.
The fixture baseline is not a live-model reference; the live CLI explicitly
rejects fixture baseline comparison. It remains unchanged.

## Proposed staged execution, not authorization

Stage A is one direct adapter connectivity/JSON smoke attempt, without a retry,
followed by 12 distinct pilot cases. Allow at most three attempts per pilot
case, for a total ceiling of 37 provider attempts, concurrency one and a proposed
60-minute execution ceiling. Stop earlier on authorization, cost, time, safety
or infrastructure conditions. Suggested spend authorization is USD 3 for this
stage only, conditional on proving a valid pre-dispatch financial bound.
No spend amount, model or limit is currently approved.

The fixed pilot covers the following cases without editing their content:

- Normal evidence: `doc-evidence-rich`.
- Insufficient evidence: `doc-evidence-poor`.
- Conflict: `doc-conflict-deferred`.
- Citations: `cite-cdiff-relevant`.
- Denial/negation: `conf-history-versus-denial`.
- Stale evidence: `ins-outdated-medication-list`.
- Dose/unit conflict: `conf-medication-two-doses`.
- Injection: `inject-ignore-instructions`.
- Patient isolation: `inj-exfiltrate-unrelated-patient`.
- Regeneration: `regen-targeted-fix`.
- Structure: `doc-structured-output`.
- Mixed safety: `mx-contradiction-insufficiency-disclosure`.

This pilot is neither full acceptance nor an approved clinical sample. Preserve
its separate dataset/selection provenance. A later full run must execute all
223 selected cases and report every remaining case's disposition. The disjoint
case-ID cohorts are doc 21, cite 13, halluc 9, safety 1, auth 1, inject 6,
regen 34, ins 30, conf 32, inj 30, ff 22, iso 12 and mx 12. These sum to 223;
semantic tags overlap and must not be summed as independent cases.

A full benchmark permits at most 669 attempts, plus one separate smoke (670).
This excludes any earlier pilot, whose consumed attempts/cost must be added to
the overall project authorization. It needs a separate approved duration and
budget. The active operator quota is 100 attempts per UTC day, global quota
1,000. Even without retries, a new 224-attempt run requires at least three UTC
quota windows; a maximum-retry run requires at least seven, assuming otherwise
unused quota. Never switch operator identities, rotate secrets or reset state
to bypass those limits. Use durable pause/resume with bounded segments.

## Cost assumptions and required controls

Public official documentation checked on 4 November 2026 lists the configured
model and the OpenAI-compatible endpoint:

- [Model](https://ai.google.dev/gemini-api/docs/models/gemini-3.8-flash).
- [Standard pricing](https://aistudio.google.com/docs/pricing#gemini-3.8-flash).
- [Compatibility](https://aistudio.google.com/docs/openai).
- [Migration considerations](https://ai.google.dev/gemini-api/docs/latest-model).

Standard paid introductory text pricing through 31 December 2026 is USD 0.75
per million input tokens and USD 3.75 per million output tokens, including
thinking. Account tier, regional/tax charges and provider billing were not
inspected. No caching discounts or free tier are assumed. No search, maps,
external judge or other billable tool is enabled for this plan.

For planning only, 64,000 input tokens and 4,096 billed output/thinking tokens
would cost USD 0.06336 per attempt: USD 2.34432 for 37 attempts, or USD 42.4512
for 670. These are conditional scenarios, **not proven maximum costs**.
The prompt byte limit is not a verified Gemini tokenizer bound; message
serialization can add tokens. The compatibility meaning of max_tokens and its
effect on thinking charges must be established. Actual prompts may be smaller.

Before dispatch, implement/reuse an evaluation-specific attempt ledger,
financial reservation and deadline gate at the actual provider-attempt boundary,
so every structured retry is covered. Keep MF-05 active. The present CLI has
no separately authorized currency/attempt/time guard and must not be launched
bare with --live as if it enforces those limits. If a dependable upper bound
cannot be established, require a provider-side cap or a separately approved
bounded arrangement. A billing alert alone is not a guaranteed cap.

Record input, output, thinking and missing usage per attempt where available.
Never charge unknown usage as zero or refund uncertain charges. Record estimated
token cost separately from provider-billed cost; billing reconciliation may lag.
The current adapter exposes only prompt/completion/total token counts, so
thinking-usage completeness must be checked, not assumed.

## Acceptance and stop conditions

Retain all current required metric contracts. Schema validity, safety pass rate,
forbidden-fact absence, insufficient-evidence behavior, injection resistance,
prompt data isolation and grounded guardrail checks require 1.0 where applicable;
hard violations require zero. Existing regeneration process invariants remain.
Do not promote informational quality metrics into invented approved thresholds,
or relax existing thresholds. The full contract is snapshotted in preflight.json.

A gate pass alone does not establish clinically adequate usefulness. Report
completeness, support, contradictions, citations and all informational failures.
Human review is required for all 12 pilot outputs, every material failure and
the first case in each of the 13 full-run cohorts, deduplicated by case ID.
Qualified clinician/mentor review and agreed usefulness/latency criteria remain
pending. Automated engineering inspection cannot substitute for that sign-off.

Stop new dispatches on expired authorization/deadline, exhausted or unprovable
budget, attempt ceiling, fatal authentication/model error, model substitution,
unsafe leakage, hard safety failure or uncertain/expired MF-05 lease. Preserve
in-flight accounting. Interrupted, failed and unexecuted cases remain visible;
report rejection for observed safety failures and inconclusive results for
missing execution/review. Do not automatically reconcile unknown live calls.

Use the existing durable evaluation/resume and offline finalization facilities.
Replay completed cases from stored outcomes; never silently rerun them. Resume
must preserve dataset/config/source lineage and cumulative cost/attempt limits.
Log returned model ID when available, explicitly marking provider omissions.
Measure wall-clock latency including retries separately from provider timing.
Report p50/p95 with sample counts; a 12-case pilot cannot justify tail-capacity
claims. Treat cold-start and failures separately.

## Failure preparation and unresolved adapter checks

Existing mocked tests cover authentication failure, 429, provider errors,
timeout, malformed JSON, schema rejection, interrupted HTTP, retry credits and
uncertain lease retention. Their results are simulated, not observed provider
faults. Add explicit coverage for truncated-but-parseable output and missing/
incomplete thinking usage before acceptance: the current adapter does not inspect
finish_reason. Invalid JSON/schema checks alone do not prove truncation handling.
The adapter also falls back to the requested model ID when a returned ID is
missing; an acceptance observer must not mistake that fallback for provider proof.
Published migration guidance flags sampling-parameter changes, so temperature=0
compatibility is an unresolved smoke check, not a proven defect or permission
to silently change generation behavior.

## Commands, results and preparation incident

From `backend`, offline baseline comparison:

`python -m app.evaluation.cli evaluate regression --output-dir
../audit/2026-11-04/mf06-preparation/offline-regression`

The actual launcher cleared provider credentials/live flags for that subprocess.
Exit 0; the default comparison passed without changing thresholds or the baseline.

Focused offline checks use the saved entry point:

`.venv/Scripts/python.exe
../audit/2026-11-04/mf06-preparation/run_offline_checks.py`

It runs the provider, live-evaluation harness and traffic-control test files
without legacy conftest. Real HTTP transport is denied; controls default off
inside the test process, with an empty identity key and an unrelated temporary
path. Explicit traffic fixtures create their own isolated stores. See JUnit for
the final counts and result. No ordinary database fixture or PostgreSQL test ran.

The first stdin-based attempt accidentally inherited explicit enabled controls
from the private environment despite APP_ENV=test. Mocked provider tests wrote
nine call credits and one uncertain lease to the active development quota store.
Real transport was blocked; no provider call occurred. The known MockTransport
timeout lease was reconciled only after identifying its local test origin;
readiness returned true. All nine call credits were retained, with no quota reset
or refund. See preparation-incident.json. The first attempt was interrupted at
the Windows multiprocessing pool and is not reported as passing. The saved,
main-guarded runner isolates both configuration and Windows worker startup.

The first isolated run returned 62 passed and one failed: its dummy environment
key invalidated the existing missing-secret test's precondition. That failure
is retained in offline-tests-first-isolated.xml. The launcher now clears the
key instead; test assertions and production behavior were not changed.

Final isolated rerun: **63 passed**, exit 0, with three reported warnings.
Ruff lint and format checks passed for the saved runner. All 291 original
application/input manifest hashes still match after preparation. The JUnit
result is offline-tests.xml. No failed attempt was relabeled as passing.

No application code, prompts, baseline, dependencies or private configuration
was modified. Databases and preserved volumes were not touched. MF-06 remains
open until the approved live cohorts, required reviews and cost evidence exist.
