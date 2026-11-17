"""Compare isolated restored databases without exporting records or changing schema."""

from __future__ import annotations

import json
import subprocess
from collections import Counter
from pathlib import Path

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

import app.models  # noqa: F401 - register application metadata
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from app.db.base import Base

REFERENCE_TABLES = {
    "patient_id": "patients",
    "encounter_id": "encounters",
    "clinical_document_id": "clinical_documents",
    "intake_id": "intake_records",
    "actor_id": "users",
    "current_revision_id": "document_revisions",
}


def clone_url(donor: str, port: int) -> URL:
    """Read credentials in memory; never print or persist the connection URL."""
    allowed = {("mediflow-demo-pg", 5546), ("mediflow-phase12-test-pg", 5547)}
    if (donor, port) not in allowed:
        raise ValueError("Only the two isolated inspection targets are permitted")
    info = json.loads(subprocess.check_output(["docker", "inspect", donor], text=True))[0]
    if info["State"]["Running"]:
        raise RuntimeError("Original source must remain stopped")
    values = dict(item.split("=", 1) for item in info["Config"]["Env"] if "=" in item)
    return URL.create(
        "postgresql+psycopg",
        username=values["POSTGRES_USER"],
        password=values["POSTGRES_PASSWORD"],
        host="127.0.0.1",
        port=port,
        database=values["POSTGRES_DB"],
    )


def checkpoint_references(url: URL, schema: str) -> tuple[dict[str, set[str]], int]:
    """Read the latest root checkpoint in each workflow; do not execute the graph."""
    if schema not in {"public", "phase12_contract_full"}:
        raise ValueError("Unexpected checkpoint namespace")
    references: dict[str, set[str]] = {key: set() for key in REFERENCE_TABLES}
    kwargs = url.translate_connect_args(username="user", database="dbname")
    with psycopg.connect(
        **kwargs,
        row_factory=dict_row,
        options=f"-cdefault_transaction_read_only=on -csearch_path={schema}",
    ) as conn:
        threads = conn.execute(
            "SELECT DISTINCT thread_id FROM checkpoints WHERE checkpoint_ns=''"
        ).fetchall()
        saver = PostgresSaver(conn)
        for row in threads:
            item = saver.get_tuple({"configurable": {"thread_id": row["thread_id"]}})
            if item is None:
                raise RuntimeError("Checkpoint vanished inside the frozen snapshot")
            state = item.checkpoint["channel_values"]
            for key, values in references.items():
                value = state.get(key)
                if value is not None:
                    values.add(str(value))
            for document in (state.get("records_context") or {}).get("clinical_documents", []):
                references["clinical_document_id"].add(str(document["id"]))
        conn.rollback()
    return references, len(threads)


def resolve_references(connection, references: dict[str, set[str]]) -> dict[str, object]:
    report = {}
    for key, table in REFERENCE_TABLES.items():
        actual = {str(row[0]) for row in connection.execute(text(f"SELECT id FROM {table}"))}
        expected = references[key]
        report[key] = {
            "referenced": len(expected),
            "resolved": len(expected & actual),
            "unresolved": len(expected - actual),
        }
    return report


def main() -> None:
    candidate = clone_url("mediflow-demo-pg", 5546)
    damaged = clone_url("mediflow-phase12-test-pg", 5547)
    own_refs, own_threads = checkpoint_references(candidate, "public")
    original_refs, original_threads = checkpoint_references(damaged, "phase12_contract_full")
    engine = create_engine(
        candidate, connect_args={"options": "-cdefault_transaction_read_only=on"}
    )
    with engine.connect() as connection:
        expected = {table.name for table in Base.metadata.sorted_tables}
        actual = set(
            connection.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname='public'")
            ).scalars()
        )
        marker = list(connection.execute(text("SELECT version_num FROM alembic_version")).scalars())
        context = MigrationContext.configure(
            connection,
            opts={
                "compare_type": True,
                "include_name": lambda name, kind, parent: kind != "table" or name in expected,
            },
        )
        differences = compare_metadata(context, Base.metadata)
        head = ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()
        counts = {
            table: connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()
            for table in sorted(expected & actual)
        }
        result = {
            "candidate": "mediflow-demo-pg cold clone; independent database, not proven backup",
            "transaction_read_only": connection.execute(
                text("SHOW transaction_read_only")
            ).scalar_one(),
            "expected_application_tables": len(expected),
            "missing_tables": sorted(expected - actual),
            "migration_marker": marker,
            "repository_head": head,
            "marker_matches": marker == [head],
            "orm_schema_difference_count": len(differences),
            "orm_schema_difference_kinds": dict(Counter(str(diff[0]) for diff in differences)),
            "row_counts": counts,
            "candidate_root_workflows": own_threads,
            "candidate_reference_resolution": resolve_references(connection, own_refs),
            "damaged_root_workflows": original_threads,
            "damaged_reference_resolution_against_candidate": resolve_references(
                connection, original_refs
            ),
            "promotion_approved": False,
        }
        connection.rollback()
    engine.dispose()
    path = (
        Path(__file__).resolve().parents[2]
        / "audit/2026-11-02/evidence/mf45-candidate-verification.json"
    )
    path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
