#!/bin/sh
# Start the API. Schema migration is a separate command: `alembic upgrade head`.
set -eu
python -c 'from app.core.config import get_settings; get_settings()'
if [ "$#" -gt 0 ]; then
  exec "$@"
fi
store="${TRAFFIC_STORE_PATH:-/var/lib/mediflow/traffic-control.sqlite3}"
mkdir -p "$(dirname "$store")"
if [ ! -f "$store" ]; then
  python -m app.usage_controls initialize
fi
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --no-proxy-headers
