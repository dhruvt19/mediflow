# MF-06 benchmark remediation — 16 November 2026

Implementation and offline verification are complete for the reproducible
defects below. Live acceptance remains failed pending a new, separate run.
This change does not establish that all 45 historical execution failures are fixed.

## Changes

- `backend/app/llm/prompts.py`: added draft/revision v2. The active example now
  uses one valid provenance value. Instructions preserve negation, units,
  uncertainty, temporal scope, supported facts and human review. Historical v1
  prompt text remains unchanged.
- `backend/app/services/documentation_agent.py`: sends the exact Pydantic JSON
  Schema in both draft and revision requests. It is generated from the same
  model used to validate responses. No alternate field names or invalid enum
  values are accepted to force a pass.
- `backend/app/llm/fake.py` and `backend/app/evaluation/runner.py`: support and
  report the new active prompt versions. Existing agent tests now address v2;
  their clinical/security assertions were retained.
- `backend/app/llm/patient_grounding.py` and `grounding.py`: preserve explicit
  field denials in compound structured entries when the field also has a
  positive assertion. Before this change, `penicillin; no known allergies`
  could ground the positive allergy after parsing discarded the empty-concept
  denial. Conflicting prose and claims are now withheld. Empty trailing
  separators do not imply a denial. Other fields remain independent.
- Patient prose must also pass grounding against the full authorized record
  snapshot before model-selected source references can establish support.
  Selecting only the positive intake entry cannot hide a conflicting note.
- `backend/app/llm/json_parse.py`: excessive integer literals and decoder
  recursion failures become bounded schema failures rather than unhandled
  parser exceptions. This is a reproduced failure mode, not proof of what
  caused the two historical unexpected errors.
- `backend/app/llm/structured.py`: logs structural validation error codes only,
  without Pydantic messages, input values, clinical payloads or raw outputs.
- `backend/app/evaluation/live_llm.py`: logs a fixed diagnostic category for
  unexpected errors, without exception text or tracebacks.
- `backend/tests/test_llm_client.py`: isolates default quota controls for mocked
  HTTP. New regressions are in `backend/tests/test_mf06_remediation.py`.

Full file inventory: `audit/2026-11-16/mf06-remediation/changed-files.json`.
The inventory describes this turn's changes relative to saved pre-edit files;
the repository already contained substantial unrelated uncommitted work.

## Verification

From `backend`, all tests used `--noconftest -p no:cacheprovider` and `APP_ENV=test`.
`PHASE12_EVIDENCE_DIR` pointed to the remediation evidence directory for
security tests that write synthetic diagnostic artifacts.

The final offline group passed **780 tests**. It covered the LLM client,
provider overload handling, facts, citations, documentation generation, live
harness with injected clients, evaluation dimensions and integration adapters,
the shipped compatible baseline regression, instruction isolation, temporal
scope, compact/signed/multiple measurements, numeric evidence and parentheses.
Its exact selection and outcomes are in `offline-tests-final.xml`.

The **15 new regressions** also passed separately after adding a log-privacy
assertion; these are included in the 780, not an additional population.
Ruff lint and format checks passed for all **28 changed Python files** using
the backend configuration. Two existing dependency deprecation warnings remain.

The first attempted group had 258 passes and six failures: five mocked HTTP
tests encountered real local quota constraints, and one security artifact test
lacked its evidence-directory environment variable. These were not suppressed.
The HTTP tests now use isolated temporary stores, and the evidence directory
was set explicitly before the successful runs.

That initial mock timeout created one local lease in the operator quota store.
Only that proven MockTransport lease was reconciled through the existing finish
API. Both original unknown-provider leases stayed byte-for-byte unchanged and
no counters were refunded. The receipt is `mock-lease-reconciliation.json`.
No real provider request occurred during these test runs.

## Preserved evidence

Before editing, all **290 frozen input/source files** were hash-verified and
archived under `audit/2026-11-16/mf06-remediation/frozen-source` with the original
manifest. Original summary, case results and status were copied as evidence.
The original run still contains **230 valid committed records**, including
223 live outcomes and seven N/A records. Its reports are unchanged.

Because current source intentionally differs now, the original source-pinned
runner must not be resumed or used to overwrite its verdict. Verify historical
evidence with:

```powershell
.venv/Scripts/python.exe ../audit/2026-11-16/mf06-remediation/verify_preserved.py
```

This verifier uses the archived source and original hash manifest. It passed
after the implementation changes. No thresholds, expected labels, dataset,
baseline or historical results were edited.

## Still unresolved

- The historical result remains **178 generated, 45 failed, acceptance failed**.
  Offline tests cannot demonstrate improved live schema success or quality.
- Raw historical model outputs and exception details were not archived. The
  exact causes of all 30 schema failures and both unexpected errors cannot be
  reconstructed from the recorded error codes alone.
- Some synthetic contradiction cases declare a contradiction only in evaluation
  annotations while providing the agent a single non-conflicting record. For
  example, `doc-conflict-deferred` supplies `allergies: penicillin`, while the
  conflicting source appears only in metadata. `regen-contradiction-dose-deferred`
  similarly has one dose and a contradiction annotation. Do not pass expected
  labels into production grounding or lower checks to conceal this mismatch.
  A separately reviewed future fixture must supply genuine conflicting source
  evidence. Existing failed results remain visible.
- Missing facts, citations, disclosures and regeneration preservation still
  need live measurement and case review. Prompt instructions are not proof of
  clinical correctness. Human review remains required.
- Free-tier provider rate limits cannot be removed by changing application
  code. Existing attempt ceilings, retained unknown leases and quota controls
  remain in place; readiness remains false.
- Connected PostgreSQL suites were not run for these database-free changes.

Next: prepare a new source-pinned run with v2 prompt provenance, resolve the
retained-lease readiness condition through the documented review process, and
run a bounded live validation. Keep the old failed run separate. Do not claim
MF-06 acceptance until the new evidence meets the unchanged checks.

No commit, deployment, storage reset, migration, paid upgrade or new live
provider call was performed during this remediation.

## Follow-up: provider schema enforcement and acceptance preflight

Added `backend/app/llm/output_contract.py` and an optional output schema on
`LlmRequest`. Documentation requests carry their Pydantic schema. The adapter
now sends strict `json_schema` response formatting to the exact official Groq
endpoint for GPT-OSS 20B/120B. Other provider/model combinations keep their
existing transport behavior. There is no unconstrained retry fallback after
provider rejection. Local Pydantic validation remains authoritative.

The wire schema is copied, closes nested objects, requires all properties,
retains nullable alternatives and validation bounds, and removes wire defaults.
The original model schema is not mutated. Wire schema bytes also count toward
the existing input limit before any quota reservation or HTTP dispatch.

The capability and strict-mode requirements were verified against
[Groq's official documentation](https://console.groq.com/docs/structured-outputs).
No claim is made that constrained syntax establishes clinical correctness.

The adapter now rejects parseable but truncated, filtered, tool-call or unknown
non-stop completions. Strict responses must explicitly report `stop`.
Explicit model refusals become non-retryable, safe provider failures. Missing
usage stays unknown. Terminal HTTP responses still release only their own
lease, and failed schema attempts retain their call credits.

Verification: **833 offline tests passed**, including the prior regressions,
14 new strict-output cases, quota controls and credential-boundary tests.
The main-guarded `run_offline_checks.py` denies actual HTTP transport, clears
live flags/credentials and isolates default quota configuration for the test
process. Explicit traffic fixtures use temporary stores. No database fixtures
or live calls ran. Ruff lint and format checks passed. Three warnings remain:
one pytest module-rewrite warning and two dependency deprecations.

The original 290 archived inputs, 230 durable records and reports verified
unchanged after these changes. A new source/config/dataset fingerprint was
prepared in `candidate-input-manifest.json`; it is not a live result.

`acceptance-preflight.json` records **accepted=false**. Two original uncertain
leases remain retained, with readiness false. The user reports a completed
review record; its path/link has been requested but has not been supplied or
matched to a model/run/version. Current-source live evidence is still absent,
and annotation/source mismatches still require review. Do not bypass these
conditions, lower thresholds or reuse old successes as a new acceptance run.

## Further completion attempt

Fixed refusal responses that omit `content`: these now remain non-retryable
refusals instead of becoming retryable provider errors. The standard opt-in
live-evaluation client factory now checks readiness before constructing the
provider client. Spare concurrency is not evidence that an uncertain request
has ended. Both behaviors have regression coverage.

The final isolated group passed **835 tests**; lint and format passed. A real,
read-only readiness preflight refused before provider client construction.
Lease rows and counters were verified unchanged; no live call occurred.
`live-readiness-recheck.json` records that result.

`contradiction-evidence-coverage.json` audits all 39 contradiction-tagged cases
against actual constructed agent prompts. It flags 22 for source-coverage
review because at least one annotated source-value fragment does not occur
literally. This is not proof of clinical invalidity: paraphrases and semantic
relationships require review. No cases were removed, labels supplied to the
model, dataset edited, thresholds lowered or old failures relabeled.

`docs/mf06-review-record-template.md` is an explicitly incomplete handover for
the required qualified review. It is not a signature or acceptance record.
Current-source live evidence, provider-terminal confirmation, fixture/source
review and qualified clinical/mentor sign-off remain outstanding. MF-06 is
therefore still open. Further identical local reruns do not resolve those
missing external facts.
