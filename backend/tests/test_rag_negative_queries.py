"""AUD-023: negative retrieval queries - reporting evidence for them is always wrong."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from app.rag.cli import _GOLDEN_PATH, _NEGATIVES_PATH, score_negative_queries
from app.rag.evaluation import NegativeQueryMetrics, NegativeQueryResult


def test_the_negative_set_is_well_formed_and_disjoint_from_the_golden_set() -> None:
    negatives = json.loads(_NEGATIVES_PATH.read_text(encoding="utf-8"))
    golden = json.loads(_GOLDEN_PATH.read_text(encoding="utf-8"))

    ids = [item["query_id"] for item in negatives["queries"]]
    assert len(ids) == len(set(ids)) >= 10
    assert negatives["review_status"] in {"proposed", "approved"}
    assert {item["kind"] for item in negatives["queries"]} == {
        "off_domain",
        "clinical_not_covered",
    }
    positive = {item["query"].casefold() for item in golden["queries"]}
    assert not positive & {item["query"].casefold() for item in negatives["queries"]}
    assert all("expected_chunk_ids" not in item for item in negatives["queries"])


class _Runtime:
    """Returns one passage for queries containing a trigger word, nothing otherwise."""

    def __init__(self, trigger: str) -> None:
        self.trigger = trigger
        self.calls: list[dict[str, object]] = []

    def retrieve(self, query: str, **kwargs: object) -> SimpleNamespace:
        self.calls.append({"query": query, **kwargs})
        hits = (
            [SimpleNamespace(chunk_id="chunk-1", rerank_score=-1.5)]
            if self.trigger in query
            else []
        )
        return SimpleNamespace(
            results=hits, retrieval_metadata=SimpleNamespace(min_rerank_score=-5.0)
        )


def test_negatives_are_scored_on_the_production_rerank_path(tmp_path: Path) -> None:
    path = tmp_path / "negatives.json"
    path.write_text(
        json.dumps(
            {
                "queries": [
                    {"query_id": "n1", "query": "weather tomorrow", "kind": "off_domain"},
                    {"query_id": "n2", "query": "acne retinoids", "kind": "clinical_not_covered"},
                ]
            }
        ),
        encoding="utf-8",
    )
    runtime = _Runtime(trigger="acne")

    metrics = score_negative_queries(runtime, path, k=5)

    assert all(call["strategy"] == "hybrid" and call["rerank"] is True for call in runtime.calls)
    assert metrics.min_rerank_score == -5.0
    assert metrics.false_evidence_rate == 0.5
    assert metrics.offenders == ("n2",)
    assert metrics.as_dict()["queries"][1]["top_rerank_score"] == -1.5


def test_an_empty_negative_set_has_no_false_evidence() -> None:
    metrics = NegativeQueryMetrics(strategy="hybrid_rerank", min_rerank_score=None, results=())

    assert metrics.false_evidence_rate == 0.0
    assert NegativeQueryResult("n", "off_domain", (), None).false_evidence is False
