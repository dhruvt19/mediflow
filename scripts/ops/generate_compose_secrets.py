"""Generate the secret files for deploy/compose/compose.production.yml (AUD-038).

Creates one file per Compose secret in a NEW directory outside the repository,
with consistent values (the owner and API passwords inside the two database
URLs match the role passwords) and collection-scoped Qdrant JWTs signed with
the generated Qdrant API key. Values are never printed; only file names are.

    python scripts/ops/generate_compose_secrets.py --output /etc/mediflow/secrets

The LLM provider key is not generated: write it yourself to ``llm_api_key``
(one line, no trailing spaces). Until that file exists, ``docker compose up``
refuses to start - deliberately.

On POSIX the directory is made 0700 and the files 0444: only root on the host
can reach them, while the non-root containers can read the bind-mounted files.
Qdrant JWTs expire (``--qdrant-token-days``); regenerate them before expiry
with ``--only qdrant`` (rotation procedure in docs/operations/PRODUCTION_DEPLOYMENT.md).
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import hashlib
import hmac
import json
import os
import secrets
import stat
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]

#: Mirrors backend/app/core/config.py: a generated value must never contain
#: a marker the API's production validation treats as a placeholder.
PLACEHOLDER_MARKERS = (
    "change-me",
    "changeme",
    "replace-me",
    "replace-with",
    "replace_with",
    "your-secret",
    "your_secret",
    "placeholder",
    "development",
    "dev-secret",
    "test-only",
    "do-not-use-in-production",
    "example",
)


class SecretGenerationError(RuntimeError):
    """The secrets could not be generated safely."""


def random_token(nbytes: int) -> str:
    """A URL-safe random token without placeholder markers or quote characters."""

    while True:
        value = secrets.token_urlsafe(nbytes)
        folded = value.casefold()
        if not any(marker in folded for marker in PLACEHOLDER_MARKERS) and len(set(value)) >= 8:
            return value


def qdrant_jwt(signing_key: str, collection: str, access: str, lifetime_days: int) -> str:
    """An HS256 Qdrant RBAC token limited to one collection (``r`` or ``rw``)."""

    def encode(value: dict[str, object]) -> bytes:
        raw = json.dumps(value, separators=(",", ":")).encode("ascii")
        return base64.urlsafe_b64encode(raw).rstrip(b"=")

    claims = {
        "exp": int(time.time()) + lifetime_days * 86_400,
        "access": [{"collection": collection, "access": access}],
    }
    message = encode({"alg": "HS256", "typ": "JWT"}) + b"." + encode(claims)
    signature = hmac.new(signing_key.encode("ascii"), message, hashlib.sha256).digest()
    return (message + b"." + base64.urlsafe_b64encode(signature).rstrip(b"=")).decode("ascii")


@dataclass(frozen=True, slots=True)
class SecretPlan:
    """Names and parameters that shape the generated values."""

    database: str
    owner_role: str
    app_role: str
    db_host: str
    qdrant_collection: str
    qdrant_token_days: int

    def database_values(self) -> dict[str, str]:
        owner = random_token(32)
        app = random_token(32)
        backup = random_token(32)
        endpoint = f"{self.db_host}:5432/{self.database}"
        return {
            "postgres_owner_password": owner,
            "migration_database_url": f"postgresql+psycopg://{self.owner_role}:{owner}@{endpoint}",
            "app_db_password": app,
            "database_url": f"postgresql+psycopg://{self.app_role}:{app}@{endpoint}",
            "backup_db_password": backup,
        }

    def application_values(self) -> dict[str, str]:
        return {
            "jwt_secret_key": random_token(64),
            "traffic_key_secret": random_token(48),
            # AUD-027 / AUD-028: the API's token to the model tier, Prometheus's
            # scrape token, and the Grafana administrator password.
            "model_server_token": random_token(48),
            "metrics_token": random_token(48),
            "grafana_admin_password": random_token(24),
        }

    def search_values(self) -> dict[str, str]:
        return {
            "elastic_password": random_token(32),
            "elasticsearch_password": random_token(32),
            "elasticsearch_ingestion_password": random_token(32),
        }

    def qdrant_values(self, signing_key: str | None = None) -> dict[str, str]:
        key = signing_key or random_token(48)
        collection, days = self.qdrant_collection, self.qdrant_token_days
        return {
            "qdrant_api_key": key,
            "qdrant_query_key": qdrant_jwt(key, collection, "r", days),
            "qdrant_ingestion_key": qdrant_jwt(key, collection, "rw", days),
        }


class SecretDirectory:
    """Writes secret files into a directory without ever overwriting one."""

    def __init__(self, path: Path) -> None:
        self._path = path.resolve()

    @property
    def path(self) -> Path:
        return self._path

    def ensure_outside_repository(self) -> None:
        if self._path == REPOSITORY_ROOT or REPOSITORY_ROOT in self._path.parents:
            raise SecretGenerationError("The secrets directory must be outside the repository.")

    def create_new(self) -> None:
        if self._path.exists() and any(self._path.iterdir()):
            raise SecretGenerationError(
                "The secrets directory already holds files; nothing was overwritten."
            )
        self._path.mkdir(parents=True, exist_ok=True)
        self._restrict(self._path, stat.S_IRWXU)

    def read(self, name: str) -> str:
        return (self._path / name).read_text(encoding="ascii").strip()

    def write(self, values: dict[str, str], *, replace: bool = False) -> list[str]:
        written: list[str] = []
        for name, value in sorted(values.items()):
            target = self._path / name
            if target.exists() and not replace:
                raise SecretGenerationError(f"{name} already exists; nothing was overwritten.")
            temporary = target.with_name(f".{name}.tmp")
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
            descriptor = os.open(temporary, flags, stat.S_IRUSR | stat.S_IWUSR)
            with os.fdopen(descriptor, "w", encoding="ascii", newline="\n") as handle:
                # No trailing newline: some consumers read the file verbatim.
                handle.write(value)
            if target.exists():
                self._restrict(target, stat.S_IRUSR | stat.S_IWUSR)
            os.replace(temporary, target)
            self._restrict(target, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
            written.append(name)
        return written

    @staticmethod
    def _restrict(path: Path, mode: int) -> None:
        # Windows has no POSIX modes; ACLs must be set separately there.
        with contextlib.suppress(OSError):
            path.chmod(mode)


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", maxsplit=1)[0])
    parser.add_argument("--output", type=Path, required=True, help="new directory for the files")
    parser.add_argument("--database", default="mediflow")
    parser.add_argument("--owner-role", default="mediflow_owner")
    parser.add_argument("--app-role", default="mediflow_app")
    parser.add_argument("--db-host", default="db", help="database host as the containers see it")
    parser.add_argument("--qdrant-collection", default="mediflow_knowledge")
    parser.add_argument("--qdrant-token-days", type=int, default=30)
    parser.add_argument(
        "--only",
        choices=["qdrant"],
        help="rotate only the Qdrant JWTs in an existing directory (same signing key)",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if not 1 <= args.qdrant_token_days <= 366:
        print("REFUSED: --qdrant-token-days must be between 1 and 366.")
        return 2
    plan = SecretPlan(
        database=args.database,
        owner_role=args.owner_role,
        app_role=args.app_role,
        db_host=args.db_host,
        qdrant_collection=args.qdrant_collection,
        qdrant_token_days=args.qdrant_token_days,
    )
    directory = SecretDirectory(args.output)
    try:
        directory.ensure_outside_repository()
        if args.only == "qdrant":
            tokens = plan.qdrant_values(directory.read("qdrant_api_key"))
            del tokens["qdrant_api_key"]
            written = directory.write(tokens, replace=True)
        else:
            directory.create_new()
            groups: list[Callable[[], dict[str, str]]] = [
                plan.database_values,
                plan.application_values,
                plan.search_values,
                plan.qdrant_values,
            ]
            values: dict[str, str] = {}
            for group in groups:
                values.update(group())
            written = directory.write(values)
    except (SecretGenerationError, OSError) as exc:
        print(f"REFUSED: {exc}")
        return 2
    print(
        json.dumps(
            {
                "event": "compose.secrets.generated",
                "directory": str(directory.path),
                "files": written,
            }
        )
    )
    if args.only is None:
        print("Next: write the LLM provider key to llm_api_key in the same directory.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
