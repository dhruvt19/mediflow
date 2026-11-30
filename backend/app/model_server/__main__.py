"""Run the model server: ``python -m app.model_server [--host H] [--port P]``.

Host and port default to ``MODEL_SERVER_HOST`` / ``MODEL_SERVER_PORT``
(127.0.0.1:8090). Startup is refused, with exit code 2, when the settings are
invalid: outside development and test that includes a missing or short
``MODEL_SERVER_TOKEN``. Without a token the server only binds to loopback.
"""

from __future__ import annotations

import argparse
import ipaddress
import sys
from collections.abc import Callable, Sequence

from pydantic import ValidationError

from app.model_server.settings import ModelServerSettings

EXIT_CONFIGURATION = 2


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m app.model_server",
        description="MediFlow model-serving tier (embeddings and reranking)",
    )
    parser.add_argument("--host", help="bind address (default: MODEL_SERVER_HOST)")
    parser.add_argument("--port", type=int, help="bind port (default: MODEL_SERVER_PORT)")
    parser.add_argument("--log-level", help="log level (default: LOG_LEVEL)")
    return parser.parse_args(argv)


def is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def configuration_errors(error: ValidationError) -> list[str]:
    """Field locations and validator messages only; inputs are hidden by the settings."""

    return [
        f"{'.'.join(str(part) for part in item['loc']) or 'settings'}: {item['msg']}"
        for item in error.errors(include_input=False, include_url=False)
    ]


def main(
    argv: Sequence[str] | None = None,
    *,
    settings_factory: Callable[[], ModelServerSettings] = ModelServerSettings,
) -> int:
    args = parse_args(argv)
    try:
        settings = settings_factory()
    except ValidationError as exc:
        for line in configuration_errors(exc):
            print(f"model server configuration refused: {line}", file=sys.stderr)
        return EXIT_CONFIGURATION
    host = args.host or settings.model_server_host
    port = args.port if args.port is not None else settings.model_server_port
    if not 1 <= port <= 65535:
        print("model server configuration refused: port out of range", file=sys.stderr)
        return EXIT_CONFIGURATION
    if not settings.authentication_required and not is_loopback(host):
        print(
            "model server configuration refused: without MODEL_SERVER_TOKEN the server "
            "binds to loopback only",
            file=sys.stderr,
        )
        return EXIT_CONFIGURATION

    import uvicorn

    from app.model_server.app import create_app
    from app.model_server.log_format import configure_model_server_logging

    configure_model_server_logging(args.log_level or settings.log_level)
    uvicorn.run(
        create_app(settings),
        host=host,
        port=port,
        log_config=None,
        access_log=False,
        proxy_headers=False,
        server_header=False,
        timeout_graceful_shutdown=20,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
