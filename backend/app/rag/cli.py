"""CLI for knowledge index init, ingest, retrieve, and evaluation.

python -m app.rag.cli init
python -m app.rag.cli ingest
python -m app.rag.cli reset
python -m app.rag.cli retrieve "contact precautions for C. difficile"
python -m app.rag.cli chunks
python -m app.rag.cli evaluate
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.rag.chunking import chunk_document
from app.rag.evaluation import (
    NegativeQueryMetrics,
    NegativeQueryResult,
    evaluate_ranked_lists,
)
from app.rag.filters import filters_from_mapping
from app.rag.ingestion import CORPUS_VERSION
from app.rag.parsing import default_corpus_root, load_corpus
from app.rag.runtime import RagRuntime

_GOLDEN_PATH = (
    Path(__file__).resolve().parents[2] / "data" / "knowledge" / "golden" / "dataset.json"
)
_NEGATIVES_PATH = _GOLDEN_PATH.with_name("negative_queries.json")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="MediFlow Phase 5 knowledge RAG CLI")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init", help="Create the Qdrant collection and Elasticsearch index if missing")
    sub.add_parser("ingest", help="Parse, chunk, embed, and upsert the synthetic corpus")
    reset = sub.add_parser("reset", help="Delete and recreate indexes (development only)")
    reset.add_argument("--force", action="store_true")
    retrieve = sub.add_parser("retrieve", help="Run hybrid retrieval")
    retrieve.add_argument("query")
    retrieve.add_argument("--top-k", type=int, default=5)
    retrieve.add_argument("--strategy", choices=["hybrid", "semantic", "lexical"], default="hybrid")
    retrieve.add_argument("--category")
    retrieve.add_argument("--document-type")
    retrieve.add_argument("--department")
    retrieve.add_argument("--no-rerank", action="store_true")
    sub.add_parser("chunks", help="Print deterministic chunk inventory for golden labeling")
    evaluate = sub.add_parser(
        "evaluate", help="Score retrieval strategies against the golden dataset"
    )
    evaluate.add_argument("--k", type=int, default=5)
    evaluate.add_argument("--dataset", type=Path, default=_GOLDEN_PATH)
    evaluate.add_argument(
        "--negatives",
        type=Path,
        default=_NEGATIVES_PATH,
        help="Queries no passage answers; scored on the production hybrid+rerank path",
    )
    evaluate.add_argument(
        "--max-false-evidence-rate",
        type=float,
        default=None,
        help="Exit 1 when more negative queries than this fraction report evidence",
    )
    args = parser.parse_args(argv)

    settings = get_settings()
    runtime = RagRuntime.create(settings)
    try:
        if args.command == "init":
            runtime.qdrant.ensure_ready()
            runtime.elasticsearch.ensure_ready()
            print(
                "Initialized collection="
                f"{runtime.qdrant.collection_name} index={runtime.elasticsearch.index_name}"
            )
            return 0
        if args.command == "reset":
            if settings.app_env.value == "production" and not args.force:
                print("Refusing to reset indexes in production without --force", file=sys.stderr)
                return 2
            runtime.qdrant.recreate()
            runtime.elasticsearch.recreate()
            print("Recreated Qdrant collection and Elasticsearch index")
            return 0
        if args.command == "ingest":
            report = runtime.ingestion.ingest_corpus()
            print(json.dumps(asdict(report), indent=2))
            return 0 if report.success else 1
        if args.command == "chunks":
            _print_chunks()
            return 0
        if args.command == "retrieve":
            filters = filters_from_mapping(
                {
                    key: value
                    for key, value in {
                        "category": args.category,
                        "document_type": args.document_type,
                        "department": args.department,
                    }.items()
                    if value
                }
            )
            result = runtime.retrieve(
                args.query,
                top_k=args.top_k,
                filters=filters,
                strategy=args.strategy,
                rerank=not args.no_rerank,
            )
            payload = {
                "query": result.query,
                "evidence_found": result.retrieval_metadata.evidence_found,
                "results": [
                    {
                        "final_rank": item.final_rank,
                        "chunk_id": item.chunk_id,
                        "document_id": item.document_id,
                        "section": item.section,
                        "version": item.version,
                        "fusion_score": item.fusion_score,
                        "semantic_score": item.semantic_score,
                        "lexical_score": item.lexical_score,
                        "rerank_score": item.rerank_score,
                        "text": item.text,
                    }
                    for item in result.results
                ],
                "retrieval_metadata": asdict(result.retrieval_metadata),
            }
            print(json.dumps(payload, indent=2, default=str))
            return 0
        if args.command == "evaluate":
            return _evaluate(
                runtime,
                dataset_path=args.dataset,
                k=args.k,
                negatives_path=args.negatives,
                max_false_evidence_rate=args.max_false_evidence_rate,
            )
        return 2
    except AppError as exc:
        print(json.dumps({"error_code": exc.error_code, "message": exc.message}), file=sys.stderr)
        return 1
    finally:
        runtime.close()


def _print_chunks() -> None:
    documents = load_corpus(default_corpus_root())
    rows = []
    for document in documents:
        for chunk in chunk_document(document):
            rows.append(
                {
                    "chunk_id": chunk.chunk_id,
                    "document_id": chunk.document_id,
                    "version": chunk.version,
                    "chunk_index": chunk.chunk_index,
                    "section": chunk.section,
                    "preview": chunk.text[:240].replace("\n", " "),
                }
            )
    print(json.dumps({"corpus_version": CORPUS_VERSION, "chunks": rows}, indent=2))


def _evaluate(
    runtime: RagRuntime,
    *,
    dataset_path: Path,
    k: int,
    negatives_path: Path | None = None,
    max_false_evidence_rate: float | None = None,
) -> int:
    dataset = json.loads(dataset_path.read_text(encoding="utf-8"))
    queries = dataset["queries"]
    strategies = (
        ("lexical", "lexical", False),
        ("semantic", "semantic", False),
        ("hybrid", "hybrid", False),
        ("hybrid_rerank", "hybrid", True),
    )
    summary = {
        "corpus_version": CORPUS_VERSION,
        "dataset_version": dataset.get("dataset_version"),
        "embedding_model": runtime.embeddings.model_name,
        "embedding_dimension": runtime.embeddings.dimension,
        "reranker_model": runtime.reranker.model_name,
        "k": k,
        "strategies": {},
    }
    for label, strategy, rerank in strategies:
        rows = []
        for item in queries:
            result = runtime.retrieve(
                item["query"],
                top_k=k,
                filters=filters_from_mapping(item.get("metadata_filters") or {}),
                strategy=strategy,  # type: ignore[arg-type]
                rerank=rerank,
            )
            relevant = set(item.get("expected_chunk_ids") or [])
            rows.append(
                (item["query_id"], [passage.chunk_id for passage in result.results], relevant)
            )
        metrics = evaluate_ranked_lists(strategy=label, k=k, rows=rows)
        summary["strategies"][label] = {
            "precision_at_k": metrics.precision_at_k,
            "recall_at_k": metrics.recall_at_k,
            "mrr_at_k": metrics.mrr_at_k,
            "queries": [
                {
                    "query_id": query.query_id,
                    "precision_at_k": query.precision_at_k,
                    "recall_at_k": query.recall_at_k,
                    "mrr_at_k": query.mrr_at_k,
                    "retrieved_ids": list(query.retrieved_ids),
                    "hits": list(query.hits),
                    "misses": list(query.misses),
                }
                for query in metrics.queries
            ],
            "misses": [
                {"query_id": query.query_id, "misses": list(query.misses)}
                for query in metrics.queries
                if query.misses
            ],
        }
    negatives = None
    if negatives_path is not None and negatives_path.is_file():
        negatives = score_negative_queries(runtime, negatives_path, k=k)
        summary["negatives"] = negatives.as_dict()
    # Hybrid + reranker is the default hybrid path when the runtime has a reranker.
    print(json.dumps(summary, indent=2))
    if (
        max_false_evidence_rate is not None
        and negatives is not None
        and negatives.false_evidence_rate > max_false_evidence_rate
    ):
        print(
            f"Negative-query gate failed: false evidence rate "
            f"{negatives.false_evidence_rate:.2f} > {max_false_evidence_rate:.2f} "
            f"({', '.join(negatives.offenders)})",
            file=sys.stderr,
        )
        return 1
    return 0


def score_negative_queries(runtime: object, path: Path, *, k: int) -> NegativeQueryMetrics:
    """Run each negative query on the production path (hybrid + rerank cut-off).

    Only that path applies the relevance cut-off; plain fusion always returns
    something, so scoring negatives elsewhere would measure nothing.
    """

    dataset = json.loads(path.read_text(encoding="utf-8"))
    results = []
    cutoff: float | None = None
    for item in dataset["queries"]:
        result = runtime.retrieve(  # type: ignore[attr-defined]
            item["query"], top_k=k, strategy="hybrid", rerank=True
        )
        cutoff = result.retrieval_metadata.min_rerank_score
        scores = [p.rerank_score for p in result.results if p.rerank_score is not None]
        results.append(
            NegativeQueryResult(
                query_id=item["query_id"],
                kind=str(item.get("kind") or ""),
                retrieved_ids=tuple(p.chunk_id for p in result.results),
                top_rerank_score=max(scores) if scores else None,
            )
        )
    return NegativeQueryMetrics(
        strategy="hybrid_rerank",
        min_rerank_score=cutoff,
        results=tuple(results),
    )


if __name__ == "__main__":
    raise SystemExit(main())
