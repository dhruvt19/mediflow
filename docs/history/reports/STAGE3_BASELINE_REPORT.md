# Stage 3 baseline

Recorded before the Stage 3 edits, then re-checked against the working tree after them.

## Repository

- Branch: `master`
- HEAD: `ed21ce8` (even with `origin/master` at the start of this work)
- Working tree at start: clean
- Working tree now: uncommitted Stage 3 edits only. Nothing was committed, reset, or pushed.

## Runtime

- Python: `backend\.venv` (the repository virtual environment)
- Formatter and linter: that environment's Ruff
- Frontend package manager: npm
- Docker was available. Containers inspected with `docker ps` and `docker inspect` (environment variables were not printed).

## Prerequisites

| Check | Result | Evidence |
|---|---|---|
| R4, port 5560 ownership | Confirmed before the acceptance run | Container `mediflow-acceptance-20261102` is running, image `postgres:16-alpine` (`sha256:cf78e76683b9…`), bind `127.0.0.1:5560`, volume `mediflow_acceptance_20261102`, database `mediflow_acceptance`, role `acceptance`, label `com.mediflow.purpose=guarded-acceptance` |
| R5, disposable database | A new disposable database was created for schema-changing pytest | Container `mediflow-stage3-pytest-20261118`, `127.0.0.1:5563/mediflow_stage3`, label `stage3-pytest-disposable`. The URL is only in the gitignored file `audit/2026-11-18/stage3/.disposable-db.env` |
| Protected port 5543 | Not used | Safety code still refuses schema lifecycle against port 5543. Pytest was pointed at 5563 |
| Acceptance database 5560 | Not used for `create_all` / `drop_all` | The acceptance runner uses `--noconftest` and its own identity guard |
| Stage 2 database 5561 | Left untouched | Container `mediflow-stage2-e2e-20261117` was already up |

## Code found before edits

- Unknown-email login returned before `verify_password`. `backend/app/services/auth_service.py` short-circuited on a missing user.
- `phase12_e2e/rebuild_synthetic.py` failed `ruff format --check`. `ruff check` was already clean.
- Two status badge components existed. Canonical UI lived in `frontend/components/ui/StatusBadge.tsx`. Nine pages still imported `frontend/components/StatusBadge.tsx`.
- Pytest teardown could leave savepoint connections open. An earlier full run had deadlocked in `drop_all`.
