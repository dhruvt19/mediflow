# Audit harness (reproducibility)

Scripts used by the independent audit. Run from `backend/` with the backend venv unless noted.

| Script | Purpose |
|---|---|
| `legacy_db_tests.py EVIDENCE_DIR [--only TESTS…]` | Runs the 96 `tests/` files outside every CI selection against one owned tmpfs PostgreSQL (reuses `phase12_e2e.EphemeralEnvironment`). |
| `orphan_tests.py EVIDENCE_DIR TESTS…` | Runs tests that need `phase12_e2e.fixtures` + fresh RAG services (evidence dir must be under `reports/ci/`). |
| `live_stack.py up|env|down` | Disposable PostgreSQL/Elasticsearch/Qdrant with generated credentials, label `com.mediflow.purpose=independent-audit`; state kept next to the script (never commit it). |
| `probe_a.py OUT.json` | Provider-free live API probe (auth, RBAC, CRUD, RAG, idempotency, billing races, files, security, latency). |
| `probe_b.py OUT.json [B1 B2 …]` | Live-LLM probes (bounded by the app's own quota store). |
| `diag_provider.py OUT.json inject|cdiff|plain` | In-process app run recording provider HTTP status/finish reason/raw content vs stored draft. |
| `inventory.py ROOT OUTDIR` | Coverage manifest. |
| `audit_data.py` + `render.py OUTDIR` | Single source for reports 08/14/15/16 and machine-readable JSON/CSV. |
| `build_pdf.py AUDIT_DIR CHROME_EXE OUT_HTML` | Consolidated PDF via headless Chrome. |

Scripts expect `live/accounts.json` and `live/state.json` beside them at run time (created by `live_stack.py up` and `probe_a.py`); those files contain disposable credentials and are intentionally not included here.
