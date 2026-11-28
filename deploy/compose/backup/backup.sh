#!/bin/sh
# Scheduled logical backups of the MediFlow PostgreSQL database (AUD-038).
#
# Runs in the postgres:16-alpine image (pg_dump/psql/pg_restore of the same
# major version as the server). Each run:
#
#   1. opens a REPEATABLE READ, READ ONLY transaction and exports its snapshot;
#   2. records, inside that snapshot, the Alembic revision and exact row counts
#      of every table in the public schema (or BACKUP_COUNT_TABLES);
#   3. runs `pg_dump --format=custom --snapshot=<that snapshot>`, so the dump
#      and the recorded counts describe exactly the same data;
#   4. checks the dump is readable (`pg_restore --list`) and hashes it; when
#      BACKUP_FILES_SOURCE is set, also archives the patient attachments
#      (<name>.files.tar.gz, taken after the snapshot) and hashes that; then
#      writes <name>.manifest.json next to <name>.dump (the manifest is
#      written last: a dump without a manifest is incomplete and is never
#      restored);
#   5. prunes old backups (always keeping the newest BACKUP_KEEP_MIN);
#   6. publishes node_exporter textfile metrics for alerting.
#
# Usage:  backup.sh --loop    run now, then every BACKUP_INTERVAL_SECONDS
#         backup.sh --once    one backup; exit status says whether it worked
#         backup.sh --check   healthcheck: last success younger than
#                             BACKUP_MAX_AGE_SECONDS
#
# Connection: libpq PG* variables (PGHOST, PGPORT, PGDATABASE, PGUSER) and the
# password file named by BACKUP_DB_PASSWORD_FILE. Credentials are never
# printed and never appear on a command line.
set -eu

BACKUP_ROOT="${BACKUP_ROOT:-/var/lib/postgresql}"
DUMP_DIR="${BACKUP_ROOT}/dumps"
METRICS_DIR="${BACKUP_ROOT}/metrics"
METRICS_FILE="${METRICS_DIR}/mediflow_backup.prom"
INTERVAL="${BACKUP_INTERVAL_SECONDS:-86400}"
RETRY="${BACKUP_RETRY_SECONDS:-900}"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-14}"
KEEP_MIN="${BACKUP_KEEP_MIN:-7}"
MAX_AGE="${BACKUP_MAX_AGE_SECONDS:-93600}"
COUNT_TABLES="${BACKUP_COUNT_TABLES:-}"
FILES_SOURCE="${BACKUP_FILES_SOURCE:-}"
COMPRESSION="${BACKUP_COMPRESSION_LEVEL:-6}"
# Per-container lock on tmpfs: a `docker compose exec backup ... --once` cannot
# overlap the scheduled run, and a killed container never leaves a stale lock.
LOCK_DIR="${BACKUP_LOCK_DIR:-/tmp/mediflow-backup.lock}"

log() {
    # $1 event suffix, $2 optional pre-rendered JSON fields (no secrets).
    if [ -n "${2:-}" ]; then
        printf '{"event":"backup.%s",%s}\n' "$1" "$2"
    else
        printf '{"event":"backup.%s"}\n' "$1"
    fi
}

die() {
    log failed "\"reason\":\"$1\"" >&2
    exit "${2:-1}"
}

require_integer() {
    case "$2" in
        ''|*[!0-9]*) die "setting $1 must be a non-negative integer" 64 ;;
    esac
}

validate_settings() {
    require_integer BACKUP_INTERVAL_SECONDS "$INTERVAL"
    require_integer BACKUP_RETRY_SECONDS "$RETRY"
    require_integer BACKUP_RETENTION_DAYS "$RETENTION_DAYS"
    require_integer BACKUP_KEEP_MIN "$KEEP_MIN"
    require_integer BACKUP_MAX_AGE_SECONDS "$MAX_AGE"
    require_integer BACKUP_COMPRESSION_LEVEL "$COMPRESSION"
    [ "$KEEP_MIN" -ge 1 ] || die "BACKUP_KEEP_MIN must be at least 1" 64
    [ "$INTERVAL" -ge 300 ] || die "BACKUP_INTERVAL_SECONDS must be at least 300" 64
    case "$COUNT_TABLES" in
        *[!a-z0-9_,]*) die "BACKUP_COUNT_TABLES may hold only lower-case table names and commas" 64 ;;
    esac
    : "${PGHOST:?PGHOST is required}"
    : "${PGDATABASE:?PGDATABASE is required}"
    : "${PGUSER:?PGUSER is required}"
    case "$PGDATABASE" in
        *[!A-Za-z0-9_-]*) die "PGDATABASE must be a plain database name" 64 ;;
    esac
}

load_password() {
    password_file="${BACKUP_DB_PASSWORD_FILE:-}"
    [ -n "$password_file" ] || die "BACKUP_DB_PASSWORD_FILE is required" 64
    [ -r "$password_file" ] || die "the backup password file is not readable" 64
    PGPASSWORD=$(cat "$password_file")
    [ -n "$PGPASSWORD" ] || die "the backup password file is empty" 64
    export PGPASSWORD
    unset password_file
}

write_metrics() {
    # $1 success (1|0), $2 end epoch, $3 duration seconds, $4 dump bytes
    mkdir -p "$METRICS_DIR"
    chmod 0755 "$METRICS_DIR"
    previous_success=0
    if [ -f "$METRICS_FILE" ]; then
        previous_success=$(sed -n 's/^mediflow_backup_last_success_timestamp_seconds{[^}]*} //p' "$METRICS_FILE")
        previous_success=${previous_success:-0}
    fi
    if [ "$1" = 1 ]; then
        last_success="$2"
    else
        last_success="$previous_success"
    fi
    labels="database=\"${PGDATABASE}\""
    tmp="${METRICS_FILE}.$$"
    {
        echo "# HELP mediflow_backup_last_success_timestamp_seconds Unix time of the last verified backup."
        echo "# TYPE mediflow_backup_last_success_timestamp_seconds gauge"
        echo "mediflow_backup_last_success_timestamp_seconds{${labels}} ${last_success}"
        echo "# HELP mediflow_backup_last_run_success Whether the most recent backup run succeeded (1) or failed (0)."
        echo "# TYPE mediflow_backup_last_run_success gauge"
        echo "mediflow_backup_last_run_success{${labels}} $1"
        echo "# HELP mediflow_backup_last_run_timestamp_seconds Unix time the most recent backup run ended."
        echo "# TYPE mediflow_backup_last_run_timestamp_seconds gauge"
        echo "mediflow_backup_last_run_timestamp_seconds{${labels}} $2"
        echo "# HELP mediflow_backup_last_duration_seconds Duration of the most recent backup run."
        echo "# TYPE mediflow_backup_last_duration_seconds gauge"
        echo "mediflow_backup_last_duration_seconds{${labels}} $3"
        echo "# HELP mediflow_backup_last_size_bytes Size of the most recent successful dump."
        echo "# TYPE mediflow_backup_last_size_bytes gauge"
        echo "mediflow_backup_last_size_bytes{${labels}} $4"
        echo "# HELP mediflow_backup_retained_count Number of complete backups currently retained."
        echo "# TYPE mediflow_backup_retained_count gauge"
        echo "mediflow_backup_retained_count{${labels}} $(retained_count)"
    } > "$tmp"
    chmod 0644 "$tmp"
    mv -f "$tmp" "$METRICS_FILE"
}

retained_count() {
    find "$DUMP_DIR" -maxdepth 1 -name '*.manifest.json' -type f 2>/dev/null | wc -l | tr -d ' '
}

prune() {
    # Newest first; the first KEEP_MIN complete backups are always kept.
    position=0
    # shellcheck disable=SC2012 # names are generated by this script
    for manifest in $(ls -1t "$DUMP_DIR"/*.manifest.json 2>/dev/null || true); do
        position=$((position + 1))
        [ "$position" -le "$KEEP_MIN" ] && continue
        if [ -n "$(find "$manifest" -mtime +"$RETENTION_DAYS" 2>/dev/null)" ]; then
            base="${manifest%.manifest.json}"
            rm -f "${base}.dump" "${base}.files.tar.gz" "$manifest"
            log pruned "\"file\":\"$(basename "$base").dump\""
        fi
    done
    # Partial files older than a day belong to runs that were killed.
    find "$DUMP_DIR" -maxdepth 1 -name '*.partial' -type f -mtime +0 -exec rm -f {} + 2>/dev/null || true
}

run_backup() {
    started=$(date -u +%s)
    stamp=$(date -u +%Y%m%dT%H%M%SZ)
    base="${PGDATABASE}-${stamp}"
    dump="${DUMP_DIR}/${base}.dump"
    manifest="${DUMP_DIR}/${base}.manifest.json"
    facts="${DUMP_DIR}/${base}.facts.partial"
    status="${DUMP_DIR}/${base}.status.partial"
    MEDIFLOW_BACKUP_DUMP_PARTIAL="${dump}.partial"
    MEDIFLOW_BACKUP_STATUS="$status"
    MEDIFLOW_BACKUP_COMPRESSION="$COMPRESSION"
    export MEDIFLOW_BACKUP_DUMP_PARTIAL MEDIFLOW_BACKUP_STATUS MEDIFLOW_BACKUP_COMPRESSION

    [ ! -e "$dump" ] && [ ! -e "$manifest" ] || { log failed '"reason":"a backup with this timestamp already exists"' >&2; return 1; }
    log started "\"file\":\"${base}.dump\""

    # One psql session holds the exported snapshot open while pg_dump runs
    # (started from inside the session with \!), so the counts recorded here
    # and the dump are taken from the same instant.
    if ! psql -X -q -At -v ON_ERROR_STOP=1 -v count_tables="$COUNT_TABLES" \
            -v facts_file="$facts" <<'SQL'
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SELECT pg_export_snapshot() AS snapshot \gset
SELECT to_regclass('public.alembic_version') IS NOT NULL AS has_alembic \gset
\if :has_alembic
SELECT coalesce(json_agg(version_num ORDER BY version_num), '[]'::json)::text AS alembic_json
  FROM public.alembic_version \gset
\else
\set alembic_json '[]'
\endif
\o :facts_file
SELECT json_build_object(
    'database', current_database(),
    'server_version', current_setting('server_version'),
    'snapshot_taken_at', to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"'),
    'alembic_version', :'alembic_json'::json,
    'table_row_counts', (
        SELECT coalesce(json_object_agg(t.table_name, t.row_count ORDER BY t.table_name), '{}'::json)
          FROM (
            SELECT c.relname AS table_name,
                   (xpath('/row/n/text()',
                          query_to_xml(format('SELECT count(*) AS n FROM %I.%I', n.nspname, c.relname),
                                       false, true, '')))[1]::text::bigint AS row_count
              FROM pg_class c
              JOIN pg_namespace n ON n.oid = c.relnamespace
             WHERE n.nspname = 'public'
               AND c.relkind IN ('r', 'p')
               AND (:'count_tables' = ''
                    OR c.relname = ANY (string_to_array(:'count_tables', ',')))
          ) AS t
    )
)::text;
\o
\setenv MEDIFLOW_BACKUP_SNAPSHOT :snapshot
\! pg_dump --no-password --format=custom --compress="$MEDIFLOW_BACKUP_COMPRESSION" --snapshot="$MEDIFLOW_BACKUP_SNAPSHOT" --file="$MEDIFLOW_BACKUP_DUMP_PARTIAL" && echo ok > "$MEDIFLOW_BACKUP_STATUS"
COMMIT;
SQL
    then
        rm -f "${dump}.partial" "$facts" "$status"
        log failed '"reason":"snapshot session or pg_dump failed"' >&2
        return 1
    fi

    if [ "$(cat "$status" 2>/dev/null || true)" != ok ] || [ ! -s "${dump}.partial" ] || [ ! -s "$facts" ]; then
        rm -f "${dump}.partial" "$facts" "$status"
        log failed '"reason":"pg_dump did not complete"' >&2
        return 1
    fi

    toc="${DUMP_DIR}/${base}.toc.partial"
    if ! pg_restore --list "${dump}.partial" > "$toc"; then
        rm -f "${dump}.partial" "$facts" "$status" "$toc"
        log failed '"reason":"dump is not readable by pg_restore"' >&2
        return 1
    fi
    toc_entries=$(grep -c -v '^;' "$toc" || true)
    rm -f "$toc"
    if [ "${toc_entries:-0}" -lt 1 ]; then
        rm -f "${dump}.partial" "$facts" "$status"
        log failed '"reason":"dump has an empty table of contents"' >&2
        return 1
    fi

    # Functions called from an `if` run without errexit, so every step that
    # must not be skipped is checked explicitly.
    mv -f "${dump}.partial" "$dump" || return 1
    size=$(wc -c < "$dump" | tr -d ' ')
    digest=$(sha256sum "$dump" | cut -d' ' -f1)
    if [ -z "$digest" ] || [ "${size:-0}" -lt 1 ]; then
        log failed '"reason":"could not hash the dump"' >&2
        return 1
    fi

    # Patient attachments are files, not rows. They are archived after the
    # database snapshot, so every file a dumped row refers to is included
    # (files added later are harmless extras). See BACKUP_AND_RESTORE.md.
    files_json='"files_archive":null'
    if [ -n "$FILES_SOURCE" ]; then
        if [ -d "$FILES_SOURCE" ]; then
            archive="${DUMP_DIR}/${base}.files.tar.gz"
            if ! tar -C "$FILES_SOURCE" -czf "${archive}.partial" .; then
                rm -f "${archive}.partial" "$dump" "$facts" "$status"
                log failed '"reason":"could not archive the patient files"' >&2
                return 1
            fi
            files_count=$(tar -tzf "${archive}.partial" | grep -c -v '/$' || true)
            mv -f "${archive}.partial" "$archive" || return 1
            files_size=$(wc -c < "$archive" | tr -d ' ')
            files_digest=$(sha256sum "$archive" | cut -d' ' -f1)
            files_json=$(printf '"files_archive":"%s","files_archive_bytes":%s,"files_archive_sha256":"%s","files_count":%s' \
                "${base}.files.tar.gz" "$files_size" "$files_digest" "${files_count:-0}")
        else
            files_json='"files_archive":null,"files_note":"source directory absent (no attachments yet)"'
        fi
    fi
    finished=$(date -u +%s)
    duration=$((finished - started))
    {
        printf '{"format":"mediflow-backup-manifest/1",'
        printf '"dump_file":"%s.dump","dump_format":"custom",' "$base"
        printf '"dump_bytes":%s,"sha256":"%s",' "$size" "$digest"
        printf '"toc_entries":%s,' "$toc_entries"
        printf '"pg_dump_version":"%s",' "$(pg_dump --version | sed 's/[^0-9.]//g')"
        printf '"started_at":"%s",' "$(date -u -d "@${started}" +%Y-%m-%dT%H:%M:%SZ)"
        printf '"finished_at":"%s",' "$(date -u -d "@${finished}" +%Y-%m-%dT%H:%M:%SZ)"
        printf '"duration_seconds":%s,' "$duration"
        printf '"consistency":"row counts and dump taken from one exported snapshot",'
        printf '%s,' "$files_json"
        printf '"source":%s}\n' "$(cat "$facts")"
    } > "${manifest}.partial" || return 1
    mv -f "${manifest}.partial" "$manifest" || return 1
    rm -f "$facts" "$status"

    log completed "\"file\":\"${base}.dump\",\"bytes\":${size},\"duration_seconds\":${duration},\"toc_entries\":${toc_entries}"
    LAST_SIZE="$size"
    LAST_DURATION="$duration"
    return 0
}

acquire_lock() {
    if ! mkdir "$LOCK_DIR" 2>/dev/null; then
        die "another backup run holds ${LOCK_DIR}" 75
    fi
    trap 'rmdir "$LOCK_DIR" 2>/dev/null || true' EXIT
    trap 'rmdir "$LOCK_DIR" 2>/dev/null || true; log stopped; exit 0' TERM INT
}

one_run() {
    LAST_SIZE=0
    LAST_DURATION=0
    run_started=$(date -u +%s)
    if run_backup; then
        prune
        write_metrics 1 "$(date -u +%s)" "$LAST_DURATION" "$LAST_SIZE"
        return 0
    fi
    write_metrics 0 "$(date -u +%s)" "$(( $(date -u +%s) - run_started ))" 0
    return 1
}

check_health() {
    [ -f "$METRICS_FILE" ] || exit 1
    last=$(sed -n 's/^mediflow_backup_last_success_timestamp_seconds{[^}]*} //p' "$METRICS_FILE")
    [ -n "$last" ] && [ "$last" -gt 0 ] || exit 1
    now=$(date -u +%s)
    [ $((now - last)) -le "$MAX_AGE" ] || exit 1
    exit 0
}

main() {
    mode="${1:---loop}"
    validate_settings
    if [ "$mode" = "--check" ]; then
        check_health
    fi
    umask 077
    mkdir -p "$DUMP_DIR"
    chmod 0700 "$DUMP_DIR"
    load_password
    case "$mode" in
        --once)
            acquire_lock
            one_run
            ;;
        --loop)
            acquire_lock
            log scheduler.started "\"interval_seconds\":${INTERVAL},\"retention_days\":${RETENTION_DAYS},\"keep_min\":${KEEP_MIN}"
            while :; do
                if one_run; then
                    pause="$INTERVAL"
                else
                    pause="$RETRY"
                fi
                sleep "$pause" &
                wait $! || true
            done
            ;;
        *)
            die "usage: backup.sh --loop | --once | --check" 64
            ;;
    esac
}

main "$@"
