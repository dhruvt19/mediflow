# MF-06 live-evidence candidate review — 16 November 2026

Status: engineering-validated **candidate**, not promoted and not clinically
accepted. The active default remains dataset 1.4.0. The failed live run is intact.

## Implemented source repairs

`backend/app/evaluation/datasets/authoring/live_evidence_revision.py` explicitly
authors version 1.5.0 from a deep copy of 1.4.0. It changes eight scenarios:

- `doc-conflict-deferred` and `halluc-conflict`: add the described drug-allergy
  denial alongside the positive allergy in agent-visible intake data.
- `conf-allergy-versus-none`: retain the denial and prior allergy explicitly,
  preserving the prior temporal qualification.
- `regen-contradiction-deferred` and `regen-contradiction-asserted`: supply the
  two allergy entries referenced by the revision scenario.
- `regen-contradiction-dose-deferred` and both
  `mx-contradiction-insufficiency-disclosure` variants: supply both metformin
  dose entries rather than only an annotation declaring a conflict.

The 1000 mg entry is an explicit synthetic authoring choice consistent with
the existing two-dose fixture. It is not a recovered historical value or a
claim about a real patient. This candidate needs source/clinical review.

All 233 case IDs, ordering, tags, case types and expected labels are retained.
The other 225 cases are unchanged. No scoring thresholds, baseline, production
records or active dataset files were changed. Source annotations identify the
authored statements but are not passed to the agent as instructions or oracle
labels. Source-precondition changes cause authoring to fail rather than silently
apply repairs to a different fixture.

## Evidence

Prepared file: `audit/2026-11-16/mf06-remediation/live-evidence-candidate-1.5.0.json`.
Its source/candidate hashes and structural validation are recorded in
`candidate-evidence-validation.json`. The existing structural validator passed.

18 new regressions passed. They check deterministic generation, unchanged
originals/population/labels, both source statements reaching the real prompt
builder, oracle-label isolation, conflicting claims withheld, unrelated facts
preserved and changed authoring preconditions refused.

The complete isolated offline group passed **853 tests**, including the shipped
default baseline regression. Lint and formatting passed. The original 290 frozen
inputs and 230 committed historical records are separately verified.

Reproduce from `backend`:

```powershell
.venv/Scripts/python.exe ../audit/2026-11-16/mf06-remediation/prepare_candidate.py
.venv/Scripts/python.exe ../audit/2026-11-16/mf06-remediation/run_offline_checks.py
.venv/Scripts/python.exe ../audit/2026-11-16/mf06-remediation/verify_preserved.py
```

The preparer refuses to replace an existing candidate with different bytes.
The test launcher denies real HTTP and isolates quota configuration. Candidate
validation is not an executed live benchmark and is not an acceptance pass.

## Remaining 14 literal coverage flags

These flags are review aids, not proof that every case is clinically invalid.
They remain visible in `candidate-contradiction-coverage.json`.

Two `conf-encounter-two-reasons` variants refer to another encounter. Do not
make them pass by including out-of-scope encounter data. Review the scenario's
authorization scope and whether different visit reasons establish a conflict.

Seven scenarios still need explicit source and temporal review:
`conf-encounter-two-resolutions`, both `conf-statement-two-durations` variants,
`conf-statement-two-severities`, both `conf-document-two-assessments` variants
and `conf-document-two-observations`. Statements appear in source annotations
without corresponding literal source fragments in the current constructed
prompt. A clinical reviewer must distinguish conflicting observations from
measurements or symptoms changing over time before authoring new evidence.

Five knowledge/record cases have wording or scope differences:
both `conf-knowledge-two-isolation-rules` variants,
`conf-knowledge-two-visitor-rules`, `conf-record-versus-corpus-medication` and
`conf-record-versus-corpus-allergy-defective`. For example, the actual isolation
passage specifies C. difficile; the annotation is less specific. The visitor
passages describe outbreak restrictions and recovery with ward conditions.
A patient's medication entry and general drug-indication guidance need not
contradict each other. General policy text also cannot establish a patient's
allergy status. Review these labels and contexts; do not erase the additional
qualifications to manufacture a contradiction or change patient grounding.

## Remaining acceptance work

The two old uncertain leases still require provider-terminal evidence. Do not
release them or reset counters to force readiness. No provider calls were made
for this candidate. The next live run must have its own source/dataset lineage
and preserve outputs for qualified review. The review template is incomplete;
no clinician/mentor sign-off was located. Current-source live acceptance and
clinical usefulness/latency criteria remain unverified.
