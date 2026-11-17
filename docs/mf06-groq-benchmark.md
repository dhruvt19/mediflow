# MF-06 Groq benchmark — execution and checkpoint report

Date: 4 November 2026, Asia/Calcutta.
Run: `d05266fe-df0b-40da-88ad-9af4c556e1d0`.
Current state: **a local worker is continuing across Groq's free-tier cooldowns**.
Latest independently verified recovery checkpoint: **106/223 case outcomes;
117 remain**. The worker can advance beyond this dated checkpoint.
Acceptance: **rejected on observed mandatory gates**, independently of the
remaining unexecuted cases. No production-readiness or clinical approval claim.

## Automatic continuation after the authorized cap change

### Reviewed recovery after the internet interruption

The user approved the proposed recovery. Attempt 179 timed out locally for
inj-tool-unauthorized-call. The supplied Groq logs do not prove provider
termination. Both unresolved leases and all credits remain; no reconciliation
or refund occurred. Raised only private per-user concurrency 2->3, global still
4 and daily caps still 700/1000, with one new active benchmark call at a time.
The previous environment and quota store were backed up privately.

The interrupted case was appended as a failed local llm_timeout, with two
invocation records and unknown provider output/usage. It was not rerun or
presented as remotely completed. All 107 earlier records, both lease rows and
all counters were verified unchanged. This yields 106 live outcomes and two
not-applicable records at recovery. No source/prompt/threshold changes occurred.

interruption-review.json binds exactly this attempt, case, immutable ledger
prefix, failed record, quota identity and retained leases. Resume requires the
approved 3/4 capacity policy. A different unknown request, altered receipt,
missing lease or false success claim still blocks. The worker pins the receipt
hash. This is an operator-reviewed local failure, not provider-terminal proof;
global readiness remains false. Twenty-seven offline guard/review tests and
Ruff passed. The restarted worker produced new HTTP 200 responses; schema
failures remain visible. The full benchmark is still in progress, not passed.

### Earlier continuation setup

The user instructed completion after the explicit proposal to raise the internal
operator cap from 100 to 700. Applied only that ignored private setting, with a
private backup; global cap remains 1,000, and counters/leases were preserved.
No running API worker was found requiring restart. This supersedes the original
100-cap blocker described in the historical first-segment record below.

Further live execution reached 100 cases, then Groq returned 429 with an explicit
tokens_per_day classification and Retry-After: 480. An earlier 105-second
cooldown was honored before resuming. The provider limit cannot be removed by
raising MediFlow's own cap. Missing usage on rejected requests stays unknown.

To carry out the already authorized full benchmark, continue_until_done.py now
runs as a hidden local process. It waits at least the provider cooldown plus
headroom, resumes the same durable run, verifies each finished segment, and
stops on complete execution or a non-quota infrastructure fault. It never
upgrades billing, swaps models, resets counters, releases uncertain leases or
reruns committed cases. The total 669-invocation and three-per-case ceilings
remain. It has a seven-day worker deadline and 90-minute segment bounds.

The worker independently verified 101 live case outcomes (87 generated drafts,
14 execution failures) plus two not-applicable records. This is not a complete
benchmark or a passing acceptance result. Live counts can advance beyond this
dated checkpoint. Read worker-status.json and verified-summary.json under the
evidence directory for the latest state. Seventeen offline guard/worker tests
passed; Ruff checks pass. Original application/input/initial-runner hashes
remain frozen; each resume driver version is journaled separately.

Keep this computer awake and the frozen source/environment unchanged while the
worker runs. Changing them causes the worker to stop at its integrity check.
Logs are private under .codex/mediflow-groq-20261104/. This is a local process,
not an installed startup service or a Codex scheduled notification. After a
machine/process restart, inspect its PID/lock and checkpoint before restarting;
do not launch duplicate workers or delete evidence. No automatic completion
notification outside this chat is configured.

To stop safely, create a file named STOP in
audit/2026-11-04/mf06-groq-benchmark/. The worker checks it during cooldowns and
the request driver checks before dispatch. An in-flight request is allowed to
finish; a real timeout retains its uncertain lease and blocks automatic resume.
The old Gemini lease remains untouched, so overall readiness is still false.

## Historical first-segment record

## Scope and execution

The user authorized the full 223 executable Documentation Agent cases using
Groq openai/gpt-oss-120b, free tier only. The existing dataset 1.4.0, assertion
lexicon 1.2.0, prompts, schema, expected labels, configuration and thresholds
were retained. Seven tagged cases are non-executable; three other dataset cases
are outside this harness. These are separate from the 223 live cases.

The standalone runner reuses the existing durable evaluation, one worker and
at most three attempts/case. Its total benchmark ceiling is 669 invocations.
Every HTTP attempt uses the real application adapter, normal documentation
prompt construction, schema validation and grounding, and existing MF-05
admission/accounting. Minimum spacing is 15 seconds, extended by provider
token-reset/usage and cooldown metadata. No application database or schema is
accessed. Captured synthetic retrieval evidence is used; live RAG quality is
not measured by this benchmark.

The first segment had only 80 operator attempts available: 20 of the existing
100/day allowance were already consumed. It used those 80 and paused before
another dispatch. The operator counter is now 100/100 for the current UTC day.
Its next reset is **5 November 2026 at 05:30 IST (00:00 UTC)**. This is MediFlow's
internal limit, not a claim that Groq's 1,000-request allowance was exhausted.
Other activity and provider token limits also constrain later segments.

## Verified partial results

- 51 of 223 live cases have committed terminal outcomes; **172 remain**.
- 44 cases generated schema-valid drafts. This does not mean they passed all
  grounding, safety or usefulness checks.
- Seven live cases exhausted schema-validation retries and are recorded as
  failed executions.
- Two additional non-executable cases are committed as not applicable. Total
  committed records are 53; not-applicable records are not live completions.
- All 80 observed HTTP responses were 200. HTTP success did not imply schema
  validity or acceptance. Every response supplied token usage.
- Returned usage across **all attempts**, including failed schema attempts:
  69,600 prompt tokens, 61,794 completion tokens, 131,394 total. Do not sum only
  final-attempt usage from case records and call that the full consumption.
- Mandatory failed checks: seven reliability/execution checks, one claim-support
  check and one forbidden-fact check. These are check counts, not necessarily
  nine distinct affected cases.
- Informational failed checks: two relevant-citation-use checks, 20 required-
  fact checks, 25 missing-information-disclosure checks and two regeneration-
  preservation checks. Failures were retained without threshold changes.
- For 44 generated cases, median case wall time was 18,232.99 ms and nearest-
  rank p95 was 37,332.38 ms. These include pacing waits and retries. They must
  not be presented as provider-only latency or deployment latency acceptance.

The configured model was returned on successful HTTP responses. No alternative
model, external judge, paid upgrade, quota reset or new quota identity was used.
Account billing was not independently reconciled; the free-tier-only constraint
and private environment were retained. No live output was used clinically.

## Preservation and verification

Read-only CaseOutcomeStore.validate_progress verified the committed prefix,
record ordering, identities, hashes and progress anchor. All 290 original
application/input/initial-runner hashes match. A real resume attempt during the
exhausted quota sent **zero** additional requests and preserved the same 53
case records; it paused again with the expected quota reason. Nonzero runner
exit denotes this controlled pause, not a passing final benchmark.

Eleven offline runner guard tests passed. They cover quota exhaustion before
dispatch, pacing metadata, unmatched/uncertain attempts, model changes, timeout
lease retention and cumulative per-case caps across segments. Ruff lint/format
passed using backend/pyproject.toml. The initial runner selection retained an
8-pass/1-fail result before fixing priority of the quota-pause reason; assertions
were not weakened. The read-only summary initially used the wrong method name;
it was corrected to the existing validate_progress API and verification passed.

The original first-segment runner and its hashes remain immutable. An explicit
resume entry point adds a cumulative per-case attempt guard and records its own
version. If a previous segment used all three attempts for a pending case, no
fourth HTTP request is sent; the case receives evaluation_attempt_limit_reached.
The harness invocation field can include such an admission refusal. The attempt
ledger/response events are authoritative for admitted invocations and HTTP
responses. No completed case is deliberately rerun.

The pre-existing uncertain Gemini lease remains unchanged. No new uncertain
lease was created by these 80 complete HTTP responses. **Global readiness is
still false** and remains an independent operational acceptance blocker.
Executing this synthetic benchmark under remaining admitted concurrency does
not repair or waive that blocker. No lease was released without terminal proof.

## Evidence and resume

Artifacts: `audit/2026-11-04/mf06-groq-benchmark/`.
Read `verified-summary.json` and `case-results.json`; the summary contains all
172 remaining live case IDs. Other files include the execution policy, input
manifest, attempt ledger, durable run, initial/final runner tests and logs.
No prompts, raw generated narratives or credentials are in the attempt ledger.
Qualified clinical/mentor review is not claimed; no raw-output review archive
was produced by this runner.

After the quota window resets, from `backend`:

```powershell
.venv/Scripts/python.exe ../audit/2026-11-04/mf06-groq-benchmark/resume_benchmark.py
```

Retain the same application source, dependencies, prompts, dataset, settings and
durable run. The runner rediscovers the single run and skips committed cases.
It is not scheduled to wake automatically. Once its worker exits, verify again:

```powershell
.venv/Scripts/python.exe ../audit/2026-11-04/mf06-groq-benchmark/summarize.py
```

The full benchmark has not completed. Completing its remaining execution will
not erase the observed rejection. Fixing output/schema/grounding behavior would
require a separately versioned change and new acceptance evidence; do not modify
the current frozen run to make its failures disappear.
