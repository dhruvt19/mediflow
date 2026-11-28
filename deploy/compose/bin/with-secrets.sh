#!/bin/sh
# Load Docker secrets into the environment, then exec the real command.
#
# MediFlow's settings (backend/app/core/config.py) are read from environment
# variables only; they have no *_FILE support. Compose mounts each secret as a
# file under /run/secrets/. For every variable NAME_FILE that points at such a
# file, this wrapper exports NAME with the file's contents (trailing newlines
# removed) and unsets NAME_FILE. Values exist only in this process's
# environment and the process it execs; they are never echoed or logged.
#
# Usage (compose):  entrypoint: ["/bin/sh", "/opt/mediflow/bin/with-secrets.sh"]
#                   command:    ["/app/docker-entrypoint.sh", ...]
set -eu

SECRETS_ROOT="/run/secrets"

fail() {
    printf '{"event":"secrets.load.failed","variable":"%s","reason":"%s"}\n' "$1" "$2" >&2
    exit 64
}

# Variable names only: values may contain anything, so the listing is parsed
# for names and each value is read through parameter expansion.
names=$(env | sed -n 's/^\([A-Z][A-Z0-9_]*\)_FILE=.*$/\1/p' | sort -u)

for name in $names; do
    eval "path=\${${name}_FILE:-}"
    [ -n "$path" ] || continue
    case "$path" in
        "$SECRETS_ROOT"/*) ;;
        *) fail "${name}_FILE" "secret files must live under ${SECRETS_ROOT}" ;;
    esac
    case "$path" in
        *..*) fail "${name}_FILE" "path traversal is not allowed" ;;
    esac
    [ -f "$path" ] || fail "${name}_FILE" "secret file is missing"
    [ -r "$path" ] || fail "${name}_FILE" "secret file is not readable by this user"
    value=$(cat "$path")
    [ -n "$value" ] || fail "${name}_FILE" "secret file is empty"
    export "$name=$value"
    unset "${name}_FILE"
done
unset value path names name

[ "$#" -gt 0 ] || fail "command" "no command given"
exec "$@"
