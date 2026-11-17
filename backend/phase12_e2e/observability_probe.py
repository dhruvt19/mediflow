"""Read existing connected-suite checkpoints from a fresh Python process.

Usage: python -m phase12_e2e.observability_probe --evidence-dir PATH
No schema initialization, graph execution, LLM calls, or database writes.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import uuid
from pathlib import Path

import psycopg
from dotenv import dotenv_values
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row

from app.core.observability import metrics, trace_context
from app.llm.fake import FakeLlmClient
from app.orchestration.graph import GraphFactory
from app.orchestration.runtime import GraphRuntime
from phase12_e2e.storage import StorageConfig


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    args = parser.parse_args()
    source = json.loads((args.evidence_dir / "connected-evidence.json").read_text())
    values = dotenv_values(Path(__file__).resolve().parents[1] / ".env.test")
    config = StorageConfig(values["TEST_DATABASE_URL"], "phase12_contract_full")
    config.validate()
    assert trace_context.get() == {}
    records = []

    class Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(record)

    logger = logging.getLogger("app.core.observability")
    logger.setLevel(logging.INFO)
    logger.addHandler(Capture())
    with psycopg.connect(
        config.dsn,
        autocommit=True,
        row_factory=dict_row,
        options="-csearch_path=public,phase12_contract_full -cdefault_transaction_read_only=on",
    ) as connection:
        assert (
            connection.execute("SHOW transaction_read_only").fetchone()["transaction_read_only"]
            == "on"
        )
        graph = GraphFactory(llm_client=FakeLlmClient()).build(
            checkpointer=PostgresSaver(connection)
        )
        runtime = GraphRuntime(None, graph)
        recovered = 0
        for identifier in source["ids"]["workflows"].values():
            snapshot = runtime.get_state(workflow_id=uuid.UUID(identifier))
            assert snapshot.values["workflow_id"] == identifier
            origin = snapshot.values["correlation_id"]
            assert origin and records[-1].correlation_id == origin
            assert records[-1].workflow_id == identifier
            recovered += 1
    assert metrics.snapshot()[("checkpoint.read", "success", "none")].count == recovered
    result = {
        "fresh_process": True,
        "read_only": True,
        "workflows_recovered": recovered,
        "checkpoint_log_correlation_verified": True,
        "live_llm_calls": 0,
    }
    (args.evidence_dir / "observability-process.json").write_text(json.dumps(result, indent=2))
    sys.stdout.write(json.dumps(result) + "\n")


if __name__ == "__main__":
    main()
