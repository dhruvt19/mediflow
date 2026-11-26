"""CLI for knowledge index init, ingest, retrieve, and evaluation.

python -m app.rag.cli init
python -m app.rag.cli ingest
python -m app.rag.cli generations
python -m app.rag.cli rollback <generation_id>
python -m app.rag.cli gc [--purge-unversioned]
python -m app.rag.cli reset
python -m app.rag.cli retrieve "contact precautions for C. difficile"
python -m app.rag.cli chunks
python -m app.rag.cli evaluate
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path

from app.core.config import Settings, get_settings
from app.core.exceptions import AppError
from app.rag.chunking import chunk_document
from app.rag.evaluation import evaluate_ranked_lists
from app.rag.filters import filters_from_mapping
from app.rag.ingestion import CORPUS_VERSION
from app.rag.parsing import default_corpus_root, load_corpus
from app.rag.runtime import RagRuntime

_GOLDEN_PATH = (
    Path(__file__).resolve().parents[2] / "data" / "knowledge" / "golden" / "dataset.json"
)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="MediFlow Phase 5 knowledge RAG CLI")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init", help="Create the Qdrant collection and Elasticsearch index if missing")
    sub.add_parser(
        "ingest", help="Publish the synthetic corpus as a new, validated knowledge generation"
    )
    generations = sub.add_parser("generations", help="List knowledge generations and states")
    generations.add_argument("--limit", type=int, default=20)
    rollback = sub.add_parser("rollback", help="Re-activate a retired knowledge generation")
    rollback.add_argument("generation_id")
    gc = sub.add_parser("gc", help="Abandon crashed runs and purge expired generations")
    gc.add_argument(
        "--purge-unversioned",
        action="store_true",
        help="Also delete pre-Stage-3 records that belong to no generation",
    )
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
    return parser


def _print_json(payload: object) -> None:
    print(json.dumps(payload, indent=2, default=str))


def _cmd_init(runtime: RagRuntime, _settings: Settings, _args: argparse.Namespace) -> int:
    runtime.qdrant.ensure_ready()
    runtime.elasticsearch.ensure_ready()
    print(
        "Initialized collection="
        f"{runtime.qdrant.collection_name} index={runtime.elasticsearch.index_name}"
    )
    return 0


def _cmd_reset(runtime: RagRuntime, settings: Settings, args: argparse.Namespace) -> int:
    if settings.app_env.value == "production" and not args.force:
        print("Refusing to reset indexes in production without --force", file=sys.stderr)
        return 2
    runtime.qdrant.recreate()
    runtime.elasticsearch.recreate()
    # Every generation's data is gone; record that instead of leaving an
    # "active" row that points at nothing.
    purged = runtime.generations.reset_all(reason="index_reset")
    print(
        "Recreated Qdrant collection and Elasticsearch index; "
        f"marked {purged} knowledge generation(s) purged"
    )
    return 0


def _cmd_ingest(runtime: RagRuntime, _settings: Settings, _args: argparse.Namespace) -> int:
    report = runtime.ingestion.ingest_corpus()
    _print_json(asdict(report))
    return 0 if report.success else 1


def _cmd_generations(runtime: RagRuntime, _settings: Settings, args: argparse.Namespace) -> int:
    active = runtime.generations.active()
    _print_json(
        {
            "active_generation_id": active.id if active else None,
            "generations": [
                record.as_dict() for record in runtime.generations.history(limit=args.limit)
            ],
        }
    )
    return 0


def _cmd_rollback(runtime: RagRuntime, _settings: Settings, args: argparse.Namespace) -> int:
    record = runtime.ingestion.rollback(args.generation_id)
    _print_json({"active_generation": record.as_dict()})
    return 0


def _cmd_gc(runtime: RagRuntime, _settings: Settings, args: argparse.Namespace) -> int:
    report = runtime.ingestion.collect_garbage(purge_unversioned=args.purge_unversioned)
    _print_json(report.as_dict())
    return 1 if report.purge_failed else 0


def _cmd_chunks(_runtime: RagRuntime, _settings: Settings, _args: argparse.Namespace) -> int:
    _print_chunks()
    return 0


def _cmd_retrieve(runtime: RagRuntime, _settings: Settings, args: argparse.Namespace) -> int:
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
    _print_json(
        {
            "query": result.query,
            "evidence_found": result.retrieval_metadata.evidence_found,
            "knowledge_generation_id": result.knowledge_generation_id,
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
    )
    return 0


def _cmd_evaluate(runtime: RagRuntime, _settings: Settings, args: argparse.Namespace) -> int:
    return _evaluate(runtime, dataset_path=args.dataset, k=args.k)


_COMMANDS: dict[str, Callable[[RagRuntime, Settings, argparse.Namespace], int]] = {
    "init": _cmd_init,
    "reset": _cmd_reset,
    "ingest": _cmd_ingest,
    "generations": _cmd_generations,
    "rollback": _cmd_rollback,
    "gc": _cmd_gc,
    "chunks": _cmd_chunks,
    "retrieve": _cmd_retrieve,
    "evaluate": _cmd_evaluate,
}


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    settings = get_settings()
    runtime = RagRuntime.create(settings)
    try:
        return _COMMANDS[args.command](runtime, settings, args)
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


def _evaluate(runtime: RagRuntime, *, dataset_path: Path, k: int) -> int:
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
    # Hybrid + reranker is the default hybrid path when the runtime has a reranker.
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
