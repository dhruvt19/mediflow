"""Export the backend's OpenAPI document without starting or reaching anything (AUD-031).

    python scripts/export_openapi.py --output frontend/lib/api-schema.json

``create_app()`` only builds routes and middleware; the database, checkpointer
and RAG clients are created in the lifespan, which this never enters. To keep
that true, every outbound socket connection is refused while the app is built,
the process runs in an empty temporary directory so no developer ``.env`` is
read, and the settings that could reach a service are pinned to inert values.

The document is written with sorted keys so that the committed copy is stable
and ``npm run contract:check`` can compare it byte for byte.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"

#: Inert values only: an unreachable database, no provider key, offline models.
PINNED_ENVIRONMENT = {
    "APP_ENV": "test",
    "APP_NAME": "MediFlow",
    "DATABASE_URL": "postgresql+psycopg://offline@127.0.0.1:9/offline",
    "MIGRATION_DATABASE_URL": "",
    "JWT_SECRET_KEY": "openapi-export-only-not-a-secret",
    "LLM_API_KEY": "",
    "LLM_LIVE_TESTS": "false",
    "EVALUATION_LIVE": "false",
    "MCP_GATEWAY_ENABLED": "false",
    "TRAFFIC_CONTROLS_ENABLED": "false",
    "HF_HUB_OFFLINE": "1",
    "TRANSFORMERS_OFFLINE": "1",
    "ELASTICSEARCH_URL": "http://127.0.0.1:9",
    "QDRANT_URL": "http://127.0.0.1:9",
}


class NetworkAccessRefused(RuntimeError):
    """Building the OpenAPI document tried to open a connection."""


def _refuse(*_args: object, **_kwargs: object) -> None:
    raise NetworkAccessRefused("OpenAPI export must not open network connections")


def build_schema() -> dict[str, object]:
    os.environ.update(PINNED_ENVIRONMENT)
    sys.path.insert(0, str(BACKEND))
    socket.socket.connect = _refuse  # type: ignore[method-assign]
    socket.socket.connect_ex = _refuse  # type: ignore[method-assign,assignment]
    socket.create_connection = _refuse  # type: ignore[assignment]
    from app.main import create_app

    return create_app().openapi()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    with tempfile.TemporaryDirectory(prefix="mediflow-openapi-") as workdir:
        previous = Path.cwd()
        os.chdir(workdir)
        try:
            schema = build_schema()
        finally:
            os.chdir(previous)
    output.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(schema, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    output.write_text(text, encoding="utf-8", newline="\n")
    print(f"Wrote {len(schema.get('paths', {}))} paths to {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
