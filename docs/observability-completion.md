# Observability completion — 12 October 2026

## 1. Initial state

HEAD: `73047372e6415cc93ef61cc71e97cede68c1c58e`.
The initial `git status --short` contained extensive pre-existing modified and
untracked backend/frontend work, including the Phase 12 runner and correlation
and patient-audit fixes. No reset, checkout, staging, commit, or push was used.
No AGENTS.md was found in the repository or its applicable parent directories.

Read README architecture/checkpoint/authorization sections, Phase 12 design and
schema-preserving E2E documentation, and inspected middleware, logging, error
handlers, graph state/runtime/nodes, retrieval, structured LLM execution,
grounding, action execution, audit, idempotency, and corresponding tests.
Existing mechanisms: opaque request correlation header, persisted workflow
correlation, explicit audit/action metadata, monotonic records/LLM timings,
per-attempt LLM diagnostics, and runtime-local MCP counters.

## 2. Gap matrix

- **A — Correlation: implemented/partial.** Origin already persisted in workflow
  state and reused in audit/action records. Preserved those fixes. Added temporary
  logging scopes sourced from state, original-correlation resume/write scopes,
  and checkpoint/action-result origin recovery for telemetry. Request and workflow
  correlations remain distinct. Connected suite verifies independent sessions,
  rebuilt runtime resume, regeneration, rejection, action metadata, and audit;
  read-only fresh-process probe verifies four retained workflows and log identity.
- **B — Structured logging: partial.** Existing formatter omitted metadata and
  exception chains could contain sensitive context. Added JSON allow-list formatter
  for application and existing standard Uvicorn console handlers; arbitrary
  messages, args, nested extra data, and exception text/tracebacks are omitted.
  Converted existing LLM records to structured fields, removed redundant workflow
  exception logging, and replaced duplicate records-retrieval success logging.
  Focused formatter/privacy and duplicate-failure tests pass.
- **C — Dependencies: partial.** Added timing/outcomes at graph start/resume/
  regeneration, node, checkpoint read/update, records, aggregate RAG, Qdrant,
  Elasticsearch, reranker protocol boundary, structured LLM/provider, grounding,
  real action dispatch/request, and mutation transaction boundaries. Original
  return values, raised exception types/chains, retries, and timeouts are preserved.
  Timeout/translation, retry, action, grounding, and graph tests verify contracts.
- **D — Metrics: missing outside MCP.** Added standard-library, locked process-local
  counters and duration sums with closed operation/outcome/category vocabularies.
  Available through `app.state.operational_metrics.snapshot()`; existing MCP
  metrics remain separate. No exporter dependency/configuration was introduced.
  Tests cover exact counts, deterministic timing, contention, snapshot isolation,
  bounded labels, and functioning without an exporter.
- **E — Classification: partial.** Added safe bounded classification for validation,
  authorization, missing resources, state/idempotency conflicts, dependency
  timeout/unavailability, provider/retrieval/structured-output/database/internal
  errors. API handlers supply classification without changing public envelopes
  or HTTP status. Returned failed actions and rejected workflows are recognized.
- **F — Audit/security: implemented; verify.** Audit transaction ownership and
  append-only behavior are untouched. Existing `patient.created` minimization,
  correlation, authorization, concurrency/idempotency, and review requirements
  are exercised by schema-preserving regression and connected tests.

Intentionally out of scope: external monitoring stack/exporter, durable metrics,
percentile histograms, distributed spans, new identity tables/migrations, retry
or timeout policies, and clinical/evaluation policy changes. Internal saver writes
inside graph.invoke are observed through workflow execution; this work does not
wrap library-owned persistence internals or claim every checkpoint write is counted.
Grounding's existing sanitization/insufficiency behavior is observed as successful
validation; clinical insufficiency is not reclassified as an operational failure.

## 3. Implementation

Paths are relative to the repository root:

- `backend/app/core/observability.py`: telemetry registry, trace scopes, bounded
  classification and synchronous observation decorator, preserving signatures.
- `backend/app/core/logging.py`: safe structured console formatting and idempotent
  handler configuration; no raw exception-chain serialization.
- `backend/app/core/middleware.py`: request count/outcome/time and scoped request IDs;
  matched route templates, fixed HTTP method vocabulary and status in logs only,
  never raw paths, patient IDs in paths, or query strings.
- `backend/app/core/exceptions.py`: safe classification and deduplicated unexpected
  diagnostics; original error response contracts retained.
- `backend/app/main.py`: expose the same process registry on application state.
- `backend/app/orchestration/runtime.py`: workflow/checkpoint operation measurements.
- `backend/app/orchestration/nodes.py`: state-derived node traces and actual review
  decisions after interrupt resumes; never count an interrupt as a completed review.
- `backend/app/services/workflow_orchestration_service.py`: original workflow trace
  for resume and approved-document checkpoint update; remove redundant tracebacks.
- `backend/app/services/records_retrieval_service.py`: success/failure measurements
  with original state identity, replacing the previous success-only timer.
- `backend/app/rag/runtime.py`: aggregate retrieval health/execution measurement,
  safe client-close diagnostics.
- `backend/app/rag/retrievers.py`: individual Qdrant and Elasticsearch measurements.
- `backend/app/rag/hybrid.py`: measure reranking at its injectable protocol boundary.
- `backend/app/llm/client.py`: real provider attempt measurements, unchanged payload.
- `backend/app/llm/structured.py`: logical-call measurements, including validation
  and retries; safe not-configured diagnostics without introducing retry behavior.
- `backend/app/llm/observability.py`: keep existing attempt/usage messages and add
  structured safe fields, retaining unknown usage as unavailable.
- `backend/app/llm/grounding.py`: observe deterministic validation without changing it.
- `backend/app/services/idempotency_service.py`: observe mutation/commit failures
  and conflicts without logging keys, fingerprints, payloads, or SQL.
- `backend/app/services/workflow_action_service.py`: observe action request outcomes
  including persisted failures/replays; recover correlation from returned metadata.
- `backend/app/workflow_actions/dispatcher.py`: measure actual handler dispatch and
  side effects under persisted action context, distinct from replay requests.
- `backend/app/workflow_actions/approval.py`: remove duplicate raw checkpoint traceback.
- `backend/tests/test_operational_observability.py`: isolated telemetry contracts.
- `backend/phase12_e2e/observability_probe.py`: independent-process, read-only recovery
  of connected-suite checkpoints; no schema setup, graph execution, or live calls.
- `docs/observability-completion.md`: gap matrix, operational semantics and evidence.

## 4. Test results

Commands run from `backend` using the existing `.venv/Scripts/python.exe`.

Final isolated command:

```powershell
.venv/Scripts/python.exe -m pytest --noconftest -p no:cacheprovider -q tests/test_operational_observability.py tests/test_llm_observability.py tests/test_llm_client.py tests/test_orchestration_unit.py tests/test_workflow_action_unit.py tests/test_regeneration_policy.py tests/test_rag_unit.py tests/test_rag_hybrid.py tests/test_documentation_agent.py tests/test_citation_grounding.py tests/test_validation_redaction.py --junitxml=C:/Users/USER/.codex/observability-evidence/unit-final.xml
```

Result: **150 passed, 0 failed, 0 skipped**; two existing dependency warnings.
An earlier run had 145 passes, one new-test fixture failure (missing encounter ID,
corrected), and two missing-fixture errors from incorrectly selecting database
patient-audit tests with --noconftest. Those database tests belong to the guarded
regression run, not the isolated command. An intermediate corrected run passed
146 tests before additional focused contracts were added.

Connected command:

```powershell
.venv/Scripts/python.exe -B -m phase12_e2e.run --suite connected --evidence-dir C:/Users/USER/.codex/observability-evidence/connected
```

Result: **28 passed, 0 failed, 0 skipped**; one existing Pydantic warning.
Repeated on final code with the same command and evidence directory
`C:/Users/USER/.codex/observability-evidence/connected-final`: **28 passed**.
Schema/original-row preservation guards passed in both runs.

Independent process command:

```powershell
.venv/Scripts/python.exe -m phase12_e2e.observability_probe --evidence-dir C:/Users/USER/.codex/observability-evidence/connected
```

Result: **4 workflows recovered**, persisted correlation in checkpoint-read logs
verified, read-only transaction enforced, zero live LLM calls.

Broader regression command:

```powershell
.venv/Scripts/python.exe -B -m phase12_e2e.run --suite regression --evidence-dir C:/Users/USER/.codex/observability-evidence/regression
```

Result: **2,046 passed, 0 unexpected failures, 1 skipped, 1 xfailed**; one existing
Pydantic warning. The skip is the opt-in live LLM test. The existing expected
failure is `test_instruction_shaped_text_is_currently_parsed_as_an_assertion`
in `test_pre_visit_summary.py`: imperative source text can be interpreted as a
clinical assertion. Its marker identifies this as a separate pre-existing
grounding/lexicon defect; changing clinical rules is outside this task. It was
not silently fixed, removed, or counted as passed. Final isolated/connected
validation follows the last console/route telemetry refinements.

Quality commands were executed against the 22 changed Python paths listed in
`C:/Users/USER/.codex/observability-evidence/changed-files.txt`:
the exact argument paths from that file were passed to
`backend/.venv/Scripts/python.exe -m ruff check` and
`backend/.venv/Scripts/python.exe -m ruff format --check`, run from repository root.
Reproduce with PowerShell:

```powershell
$observabilityFiles = Get-Content C:/Users/USER/.codex/observability-evidence/changed-files.txt
backend/.venv/Scripts/python.exe -m ruff check $observabilityFiles
backend/.venv/Scripts/python.exe -m ruff format --check $observabilityFiles
git -c core.safecrlf=false diff --check -- $observabilityFiles
```

Both passed; **22 files already formatted**. `git diff --check -- <changed paths>`
passed. Whole-workspace diff checking reports only existing trailing blank lines
in `frontend/app/dashboard/encounters/page.tsx` and `frontend/app/dashboard/page.tsx`;
these unrelated files were not changed by this task.

## 5. Security and privacy review

Structured output drops arbitrary log messages/format arguments, exceptions,
nested data, and unknown extra fields instead of attempting to recognize PHI.
IDs exist only in logs, never metrics; emitted string fields are capped at 256
characters and JSON escaped. Correlation header/API persistence contracts remain
unchanged, including opaque headers. Clinical/encounter/patient values, SQL,
prompts, completions, headers, keys and credentials are not instrumentation data.
Console handlers use the safe formatter; custom third-party sinks/handlers remain
operator-owned and must independently honor the same privacy contract.

Metric keys are exactly `(operation, outcome, error_category)`. All three use
closed vocabularies; no request path, provider error text, resource identifier,
model response, or free text becomes a label. Snapshots are copies under a lock.
No endpoint exports IDs/metrics without authorization. Audit mutation/transaction
and append-only enforcement are unchanged; operational events are separate.

## 6. Regression review and metric interpretation

No authorization, approval, idempotency hash, workflow identity/state graph,
checkpoint schema/namespace, audit transaction, provider timeout/retry, or public
API schema was changed. Database tests use only the existing guarded adapter:
no create_all/drop_all, checkpointer setup, migrations, or database resets.

Workflow durations cover synchronous execution segments (start/resume/generation),
not time waiting for a human. Review decisions count decisions returned by the resumed interrupt, not durable
transaction acknowledgements; their latency sum is zero because human waiting
time cannot be inferred from a node. Audit remains the durable review evidence.
Provider counts represent transport attempts; llm.complete counts logical calls
including retry/JSON/schema validation. RAG aggregate/subdependency, graph/node,
and action request/dispatch are distinct series and must not be summed as though
they were unique workflows or provider calls. Replays count action requests but
not dispatches. Concurrent user requests share one process registry by design.
Metrics reset at process restart; workers have independent tallies. Duration sums
and counts permit averages, not percentiles. No metrics are sent externally.

## 7. Unverified items

Live-provider behavior, external aggregation/exporter, production deployment,
and a full OS process restart followed by HTTP mutation were not exercised.
Independent-process checkpoint reading and fresh-runtime HTTP resume were
exercised separately. Existing optional live tests remain gated; no live provider
was called by this task. No claim of distributed tracing or external collection. The separately marked
pre-visit-summary assertion grammar defect remains outside observability scope.

## 8. Final Git state

HEAD is unchanged. Pre-existing dirty/untracked work remains. Changes made by
this task are restricted to the implementation paths above; no frontend,
schema, migration, checkpoint initialization, or audit implementation changes.
No commit or push occurred. Final status evidence is saved with test artifacts.

## 9. Acceptance verdict

**PASS for the requested observability scope.** Final isolated tests: 150 passed;
final connected acceptance: 28 passed; broader guarded regression: 2,046 passed,
1 live-provider skip, 1 documented pre-existing expected failure. All changed
Python files pass Ruff lint/format and scoped diff checks. Fresh-process read-only
recovery verifies persistent trace metadata. External monitoring and deployment
remain explicitly unverified/out of scope; no commit or push was performed.
