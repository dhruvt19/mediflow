#!/bin/sh
# One-shot deploy step: bring the schema to this image's head, then converge
# the database roles. Runs with the owner login (MIGRATION_DATABASE_URL); the
# API never migrates on startup (backend/app/db/startup.py).
#
# Order matters:
#   1. alembic upgrade head          - application tables
#   2. app.db.setup_checkpoints      - LangGraph checkpoint tables (AUD-047)
#   3. app.db.provision_roles        - least-privilege API login (AUD-039);
#                                      idempotent, re-grants new tables
#   4. provision_backup_role.py      - read-only login for the backup service
#
# Every step is idempotent, so re-running a failed deploy is safe.
set -eu

log() {
    printf '{"event":"deploy.migrate.%s","step":"%s"}\n' "$1" "$2"
}

: "${MIGRATION_DATABASE_URL:?MIGRATION_DATABASE_URL (owner login) is required}"
: "${DATABASE_URL:?DATABASE_URL (API login, same database) is required}"
: "${MEDIFLOW_APP_DB_PASSWORD:?MEDIFLOW_APP_DB_PASSWORD is required}"
: "${MEDIFLOW_BACKUP_DB_PASSWORD:?MEDIFLOW_BACKUP_DB_PASSWORD is required}"

cd /app

log started alembic
alembic upgrade head
log finished alembic

log started checkpoints
python -m app.db.setup_checkpoints
log finished checkpoints

log started app_role
python -m app.db.provision_roles --role "${MEDIFLOW_APP_DB_ROLE:-mediflow_app}"
log finished app_role

log started backup_role
python /opt/mediflow/bin/provision_backup_role.py --role "${MEDIFLOW_BACKUP_DB_ROLE:-mediflow_backup}"
log finished backup_role

# Leave nothing derived from the owner credentials in the environment of any
# process that might outlive this script.
unset MIGRATION_DATABASE_URL MEDIFLOW_APP_DB_PASSWORD MEDIFLOW_BACKUP_DB_PASSWORD
log finished all
