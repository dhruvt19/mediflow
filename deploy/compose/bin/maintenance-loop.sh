#!/bin/sh
# Scheduled maintenance for the production compose stack (AUD-040/AUD-041).
#
# Runs `python -m app.jobs.purge_expired` immediately and then every
# MEDIFLOW_MAINTENANCE_INTERVAL_SECONDS (default: hourly). The job is
# idempotent and prints counts only. A failed run is logged and retried at the
# next interval; it never stops the loop, and a stop signal ends it promptly.
#
# After every successful run the time is written to
# ${MEDIFLOW_MAINTENANCE_STATUS_PATH} so a healthcheck can tell a stuck loop
# from a healthy one.
set -eu

interval="${MEDIFLOW_MAINTENANCE_INTERVAL_SECONDS:-3600}"
status_file="${MEDIFLOW_MAINTENANCE_STATUS_PATH:-/tmp/maintenance-last-success}"

case "$interval" in
    ''|*[!0-9]*) echo '{"event":"maintenance.config.invalid","setting":"interval"}' >&2; exit 64 ;;
esac
[ "$interval" -ge 60 ] || { echo '{"event":"maintenance.config.invalid","setting":"interval_min_60"}' >&2; exit 64; }

sleeper=""
stop() {
    [ -n "$sleeper" ] && kill "$sleeper" 2>/dev/null || true
    echo '{"event":"maintenance.loop.stopped"}'
    exit 0
}
trap stop TERM INT

echo "{\"event\":\"maintenance.loop.started\",\"interval_seconds\":${interval}}"
while :; do
    if python -m app.jobs.purge_expired; then
        date -u +%s > "$status_file"
    else
        echo "{\"event\":\"maintenance.purge_expired.failed\",\"exit_code\":$?}" >&2
    fi
    sleep "$interval" &
    sleeper=$!
    wait "$sleeper" || true
    sleeper=""
done
