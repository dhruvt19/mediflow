# R14 — guarded acceptance runner

## Port ownership

Confirmed with read-only inspect before the final runner started.

| Field | Value |
|---|---|
| Container | `mediflow-acceptance-20261102` |
| State | running (it was already up; it was not recreated) |
| Bind | `127.0.0.1:5560 -> 5432` |
| Database | `mediflow_acceptance` |
| Label | `com.mediflow.purpose=guarded-acceptance` |

The private identity file and `test.env` exist under `%USERPROFILE%\.codex\mediflow-acceptance-20261102`. Their contents were not printed. The runner's storage check passed, because the suites started against that database. The volume was not reset.

## Final run

From `backend`, no `--match`, provider key cleared by the runner. Evidence: `audit/2026-11-18/stage3/acceptance-complete`.

```text
.\.venv\Scripts\python.exe -m phase12_e2e.run --isolated-acceptance --suite <suite> --evidence-dir ..\audit\2026-11-18\stage3\acceptance-complete\accepted-<suite>
```

Order: connected, regression, security, lifecycle. Exit codes are in `accepted-<suite>-exit.txt`.

| Suite | Exit | Result |
|---|---|---|
| connected | 0 | 28 passed, 142.39s |
| regression | 0 | 2585 passed, 1 skipped, 1100.79s |
| security | 0 | 215 passed, 438.28s |
| lifecycle | 0 | 23 passed, 26.64s |

`suite_result` accepted each suite. The regression skip is `test_live_openai_compatible_knowledge_query`. Selection for each suite has `match` null, `isolated_acceptance` true, and checkpoint schema `phase12_acceptance`.

The runner uses `--noconftest` and `phase12_e2e.fixtures`. It does not run pytest `create_all` / `drop_all`.

## What changed before this run

- Connected cases script `documentation_draft.v2` and `documentation_revision.v2`, which is the prompt the documentation agent sends. The assertion checks that same version.
- The regression fixture calls the real `GraphRuntime.create` for any URL that is not the acceptance database.
- When the acceptance env file does not set `TRAFFIC_CONTROLS_ENABLED`, the runner sets it to `false` for that process. Production limits were not raised. `backend/.env` was not edited.
- The LLM observability test double accepts the `timeout` argument the client sends.
- A failed workflow start deletes the new checkpoint thread. The full regression suite includes `test_traffic_provider_denial_rolls_back_real_graph_checkpoints`, which passed. A earlier `--match` of that one test also passed and is not this claim.

## First failing run, preserved

`audit/2026-11-18/stage3/acceptance` was not overwritten.

| Suite | Exit | Result |
|---|---|---|
| connected | 1 | 3 failed, 25 passed, 102.80s |
| security | 0 | 215 passed, 265.73s |
| regression | 1 | 13 failed, 2572 passed, 1 skipped, 1199.38s |
| lifecycle | 0 | 23 passed, 18.39s |

`python -m phase12_e2e.summarize_acceptance` reads only `audit/2026-11-02/acceptance`. Its exit 0 is historical and is not this run.
