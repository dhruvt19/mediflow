"""Read-only MF-45 evidence; never repairs storage or exports clinical rows."""

from __future__ import annotations

import argparse
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

import psycopg
from dotenv import dotenv_values
from psycopg import sql

from app.db.base import Base
from phase12_e2e.storage import StorageConfig


@dataclass(frozen=True)
class StorageDiagnostic:
    """Inspect only the explicitly protected existing database and container."""

    config: StorageConfig

    def collect(self) -> dict[str, object]:
        import app.models  # noqa: F401 - register expected application metadata

        result: dict[str, object] = {}
        inspected = json.loads(
            subprocess.check_output(
                ["docker", "inspect", "mediflow-phase12-test-pg"], text=True, timeout=15
            )
        )[0]
        result["container"] = {
            "name": inspected["Name"],
            "created": inspected["Created"],
            "image_id": inspected["Image"],
            "mounts": inspected["Mounts"],
            "port_bindings": inspected["HostConfig"]["PortBindings"],
            "labels": inspected["Config"].get("Labels"),
        }
        # Never serialize Config.Env: it can contain database credentials.
        with psycopg.connect(self.config.dsn, connect_timeout=5) as connection:
            connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            connection.execute("SET LOCAL statement_timeout = '5s'")
            result["read_only"] = connection.execute("SHOW transaction_read_only").fetchone()[0]
            result["server_version"] = connection.execute("SHOW server_version").fetchone()[0]
            result["archive_mode"] = connection.execute("SHOW archive_mode").fetchone()[0]
            result["wal_level"] = connection.execute("SHOW wal_level").fetchone()[0]
            result["archive_command_configured"] = connection.execute(
                "SELECT current_setting('archive_command') NOT IN ('', '(disabled)')"
            ).fetchone()[0]
            result["alembic_head"] = connection.execute(
                "SELECT version_num FROM public.alembic_version"
            ).fetchall()
            tables = connection.execute(
                "SELECT schemaname, tablename FROM pg_tables "
                "WHERE schemaname NOT IN ('pg_catalog', 'information_schema') "
                "ORDER BY 1, 2"
            ).fetchall()
            result["tables"] = tables
            actual = {name for schema, name in tables if schema == "public"}
            expected = {table.name for table in Base.metadata.sorted_tables}
            result["missing_application_tables"] = sorted(expected - actual)
            result["unexpected_public_tables"] = sorted(actual - expected - {"alembic_version"})
            result["row_counts"] = {
                f"{schema}.{name}": connection.execute(
                    sql.SQL("SELECT count(*) FROM {}.{}").format(
                        sql.Identifier(schema), sql.Identifier(name)
                    )
                ).fetchone()[0]
                for schema, name in tables
            }
            connection.rollback()
        return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    values = dotenv_values(Path(__file__).resolve().parents[1] / ".env.test")
    config = StorageConfig(values["TEST_DATABASE_URL"], "phase12_contract_full")
    report = StorageDiagnostic(config).collect()
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({"missing_application_tables": report["missing_application_tables"]}))


if __name__ == "__main__":
    main()
