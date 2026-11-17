"""Independent-process recovery probe; emit only structural counts and booleans."""

from __future__ import annotations

import json
import os
import sys
import uuid

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row
from sqlalchemy.engine import make_url


def main() -> None:
    target = make_url(os.environ["DATABASE_URL"])
    if (target.host, target.port, target.database) != ("127.0.0.1", 5558, "mediflow_mf04_faults"):
        raise RuntimeError("Only the isolated MF-04 fault database is permitted")
    workflow = str(uuid.UUID(sys.argv[1]))
    key = sys.argv[2]
    dsn = target.set(drivername="postgresql").render_as_string(hide_password=False)
    with psycopg.connect(
        dsn, row_factory=dict_row, options="-cdefault_transaction_read_only=on"
    ) as connection:
        saved = PostgresSaver(connection).get_tuple({"configurable": {"thread_id": workflow}})
        assert saved is not None
        values = saved.checkpoint["channel_values"]
        replay = connection.execute(
            "SELECT response_body FROM idempotency_keys WHERE idempotency_key=%s", (key,)
        ).fetchone()["response_body"]
        rows = connection.execute(
            "SELECT id,clinical_document_id FROM document_revisions WHERE workflow_id=%s",
            (workflow,),
        ).fetchall()
        document = values.get("clinical_document_id")
        exists = (
            connection.execute(
                "SELECT EXISTS(SELECT 1 FROM clinical_documents WHERE id=%s)", (document,)
            ).fetchone()["exists"]
            if document
            else False
        )
        result = {
            "stage": values.get("current_stage"),
            "attempt": values.get("regeneration_attempt", 0),
            "revision_count": len(rows),
            "replay_present": replay is not None,
            "document_resolves": exists,
            "revision_link_matches": any(
                str(row["clinical_document_id"]) == document for row in rows
            )
            if document
            else False,
        }
        connection.rollback()
    print(json.dumps(result))


if __name__ == "__main__":
    main()
