# MF-03 compatible deterministic baseline review

Date: 2 November 2026. Status: default offline regression command repaired.

Published `backend/data/evaluation/baselines/mediflow_ai_eval-1.4.0.json`
through the existing `write-baseline` CLI, first as a candidate and then copied
byte-for-byte after review. Existing baselines were not overwritten.

## Review and acceptance evidence

- Dataset: `mediflow_ai_eval` 1.4.0, 233 captured cases.
- Assertion lexicon: 1.2.0; ranking source: `captured_fixture`; live LLM: false.
- 131 metric values and 54 informational failure signatures retained.
- Candidate and published-default comparisons: gate pass, comparable true,
  acceptance_changed false, gating_regressed false, no introduced/reintroduced
  failures. Metrics marked not applicable remain explicitly incomparable;
  missing live reliability/latency evidence is not converted into a pass.
- Configuration, dataset and known-failure file hashes match before/after.
  No thresholds, dataset labels, known failures or evaluator logic were changed.
- No provider calls, database access, schema changes or baseline metric editing.

This establishes a **new version-compatible deterministic reference**. It is not
an improvement claim against the old lexicon, a live-model baseline, or evidence
that intentionally defective fixture outputs have been fixed. All 54 diagnostic
signatures remain visible rather than being suppressed to obtain a green gate.

## Checks

From `backend`:

```powershell
.venv/Scripts/python.exe -m app.evaluation.cli write-baseline --output ../audit/2026-11-02/evidence/mf03-baseline-candidate.json
.venv/Scripts/python.exe -m app.evaluation.cli evaluate regression --baseline ../audit/2026-11-02/evidence/mf03-baseline-candidate.json --output-dir ../audit/2026-11-02/evidence/mf03-candidate-comparison
.venv/Scripts/python.exe -m app.evaluation.cli evaluate regression --output-dir ../audit/2026-11-02/evidence/mf03-default-regression
.venv/Scripts/python.exe -m pytest --noconftest -p no:cacheprovider -q tests/test_evaluation_current_baseline.py tests/test_evaluation_regression.py tests/test_evaluation_regression_integrity.py tests/test_evaluation_configuration.py
```

Both CLI comparisons exit 0. The broader test selection gives **86 passed and
1 failed**. The new public-CLI/default-path regression test passes. The existing
`test_evaluation_package_does_not_call_mutation_services` source scan fails on
the literal `llm_api_key` in a pre-existing durable-evaluation credential-in-URL
redaction check. Evaluation production source was not modified in this task.
The guard was not weakened, skipped or marked expected-failure. Review that
guard's intended credential-access boundary separately; this task does not claim
the whole selection is green. Ruff lint/format on both new Python files passes.
An additional standalone rerun of the new default-path test passed (1 test).

Artifacts: `audit/2026-11-02/evidence/mf03-*`, including JUnit, full comparison
reports and before/after input hashes. Baseline generation uses existing frozen
schema, provenance/contract snapshots and writer validation (failing/incomplete
runs cannot become baselines). Fresh compatibility and integrity checks ran.
