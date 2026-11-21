"""Ingest the versioned synthetic corpus using real locked local models."""

from __future__ import annotations

import json
import os
from dataclasses import asdict
from pathlib import Path

from app.core.config import get_settings
from app.rag.runtime import RagRuntime


def main() -> None:
    """No model substitutes, developer index or external inference provider."""
    settings = get_settings()
    if not settings.is_test or not settings.elasticsearch_index.startswith("mediflow_test_"):
        raise ValueError("Only freshly owned test corpus ingestion is permitted")
    runtime = RagRuntime.create(settings)
    try:
        report = runtime.ingestion.ingest_corpus(
            Path(__file__).resolve().parents[1] / "data/knowledge/corpus"
        )
        if not report.success:
            raise RuntimeError("Fresh real-model corpus ingestion failed")
        target = Path(os.environ["PHASE12_EVIDENCE_DIR"]) / "corpus-ingestion.json"
        target.write_text(
            json.dumps(
                {"status": "PASS", "report": asdict(report), "model_substitutes": False}, indent=2
            ),
            encoding="utf-8",
        )
    finally:
        runtime.close()


if __name__ == "__main__":
    main()
