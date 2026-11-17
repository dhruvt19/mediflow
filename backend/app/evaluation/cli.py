"""Developer CLI for Phase 10 evaluation.

Exit codes:
    0  evaluation gate passed
    1  evaluation gate failed or a known failure was not detected
    2  configuration, dataset, baseline, or infrastructure error

Examples:
    python -m app.evaluation.cli evaluate all
    python -m app.evaluation.cli evaluate retrieval
    python -m app.evaluation.cli evaluate regression
    python -m app.evaluation.cli evaluate llm --live
    python -m app.evaluation.cli validate-dataset
    python -m app.evaluation.cli dataset-coverage
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from uuid import UUID

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.logging import configure_logging
from app.evaluation.configuration import load_configuration
from app.evaluation.datasets.coverage import (
    build_dataset_coverage,
    render_coverage_markdown,
    render_coverage_text,
)
from app.evaluation.datasets.golden import load_golden_retrieval_dataset
from app.evaluation.datasets.loader import load_dataset
from app.evaluation.datasets.validation import EvaluationDatasetValidator
from app.evaluation.durability import StorageError
from app.evaluation.errors import BaselineMismatchError, EvaluationError
from app.evaluation.evaluators.ranking import CapturedRankingSource, RetrieverRankingSource
from app.evaluation.paths import (
    baseline_path,
    configuration_path,
    dataset_path,
    known_failures_path,
)
from app.evaluation.regression import (
    baseline_from_report,
    compare_to_baseline,
    load_baseline,
    load_known_failures,
    verify_known_failures,
    write_baseline,
)
from app.evaluation.reporting import render_text, write_reports
from app.evaluation.runner import (
    EvaluationRunner,
    evaluators_for_suite,
    manifest_from_settings,
)

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_ERROR = 2

_SUITES = (
    "retrieval",
    "documentation",
    "grounding",
    "safety",
    "injection",
    "regeneration",
    "all",
    "regression",
    "llm",
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="MediFlow Phase 10 evaluation")
    sub = parser.add_subparsers(dest="command", required=True)
    evaluate = sub.add_parser("evaluate", help="Run an evaluation suite")
    evaluate.add_argument("suite", choices=_SUITES)
    evaluate.add_argument("--dataset", type=Path, default=None)
    evaluate.add_argument("--config", type=Path, default=None)
    evaluate.add_argument("--baseline", type=Path, default=None)
    evaluate.add_argument("--output-dir", type=Path, default=None)
    recovery = evaluate.add_mutually_exclusive_group()
    recovery.add_argument("--resume-run", type=UUID, default=None)
    recovery.add_argument("--finalize-run", type=UUID, default=None)
    evaluate.add_argument(
        "--live",
        action="store_true",
        help=(
            "Live run. retrieval scores configured indexes; "
            "llm scores DocumentationAgent and requires LLM_LIVE_TESTS"
        ),
    )
    evaluate.add_argument(
        "--strict",
        action="store_true",
        help="Fail the process on informational failures as well as gating failures",
    )
    validate = sub.add_parser("validate-dataset", help="Validate the versioned dataset")
    validate.add_argument("--dataset", type=Path, default=None)
    coverage = sub.add_parser("dataset-coverage", help="Render the dataset coverage report")
    coverage.add_argument("--dataset", type=Path, default=None)
    coverage.add_argument("--markdown", action="store_true")
    write = sub.add_parser("write-baseline", help="Write a deterministic baseline snapshot")
    write.add_argument("--dataset", type=Path, default=None)
    write.add_argument("--config", type=Path, default=None)
    write.add_argument("--output", type=Path, default=None)
    args = parser.parse_args(argv)
    try:
        if args.command == "evaluate" and args.finalize_run is not None:
            if (
                args.suite != "llm"
                or args.output_dir is None
                or args.config is not None
                or args.strict
                or args.baseline is not None
                or args.live
            ):
                raise StorageError(
                    "Offline finalization requires an output directory and no overrides"
                )
            from app.evaluation.durable_llm import reconstruct_durable_evaluation

            report = reconstruct_durable_evaluation(
                args.output_dir, args.finalize_run, dataset_file=args.dataset
            )
            print(render_text(report))
            return EXIT_FAILED if report.summary.get("gate") == "fail" else EXIT_OK
        # Offline reconstruction must not consult settings or configure shared logging.
        configure_logging(get_settings().log_level)
        if args.command == "validate-dataset":
            dataset = load_dataset(args.dataset or dataset_path())
            result = EvaluationDatasetValidator().validate(dataset)
            if result.reported:
                counts: dict[str, int] = {}
                for issue in result.reported:
                    counts[issue.code] = counts.get(issue.code, 0) + 1
                summary = ", ".join(f"{code}={n}" for code, n in sorted(counts.items()))
                print(f"reported findings (not blocking): {summary}", file=sys.stderr)
            result.raise_if_failed()
            print(f"valid dataset {dataset.name} {dataset.version} cases={len(dataset.cases)}")
            return EXIT_OK
        if args.command == "dataset-coverage":
            dataset = load_dataset(args.dataset or dataset_path())
            report = build_dataset_coverage(
                dataset, validation=EvaluationDatasetValidator().validate(dataset)
            )
            print(
                render_coverage_markdown(report) if args.markdown else render_coverage_text(report)
            )
            return EXIT_OK
        if args.command == "write-baseline":
            return _write_baseline(args)
        if args.command == "evaluate":
            return _evaluate(args)
    except (EvaluationError, BaselineMismatchError, StorageError) as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_ERROR
    except AppError as exc:
        print(f"{exc.error_code}: {exc.message}", file=sys.stderr)
        return EXIT_ERROR
    return EXIT_ERROR


def _evaluate(args: argparse.Namespace) -> int:
    settings = get_settings()
    config = load_configuration(args.config or configuration_path())
    if args.strict:
        config = config.model_copy(update={"strict_informational": True})
    output_dir = args.output_dir or Path(settings.evaluation_output_dir)
    if not output_dir.is_absolute():
        output_dir = Path.cwd() / output_dir
    if args.suite == "llm":
        return _evaluate_live_llm(args, config, output_dir, settings)
    if args.resume_run or args.finalize_run:
        raise EvaluationError("Durable recovery is available only for the llm suite.")
    if args.live:
        if not settings.evaluation_live:
            raise EvaluationError("Refusing live evaluation because EVALUATION_LIVE is false.")
        return _evaluate_live(args, config, output_dir)
    dataset = load_dataset(args.dataset or dataset_path())
    suite_name = "all" if args.suite == "regression" else args.suite
    source = CapturedRankingSource()
    evaluators = evaluators_for_suite(suite_name, source)
    manifest = manifest_from_settings(settings, ranking_source=source.name)
    report = EvaluationRunner(
        config,
        evaluators,
        manifest,
        suites=[suite_name],
    ).run(dataset)
    comparison = None
    known_misses = []
    if args.suite == "regression" or args.baseline:
        baseline = load_baseline(args.baseline or baseline_path())
        comparison = compare_to_baseline(
            report,
            baseline,
            config,
            retired_signatures=_retired_signatures(report),
        )
    if args.suite == "regression":
        known = load_known_failures(known_failures_path())
        known_misses = verify_known_failures(known, evaluators_for_suite("all", source), k=config.k)
        report.failures.extend(known_misses)
        if known_misses:
            report.summary["gate"] = "fail"
            report.summary["gating_failure_count"] = int(
                report.summary.get("gating_failure_count") or 0
            ) + len(known_misses)
    write_reports(report, output_dir, comparison)
    print(render_text(report, comparison))
    if report.summary.get("gate") == "fail":
        return EXIT_FAILED
    if comparison is not None and comparison.gating_regressed:
        return EXIT_FAILED
    return EXIT_OK


def _evaluate_live_llm(
    args: argparse.Namespace,
    config: object,
    output_dir: Path,
    settings: object,
) -> int:
    from app.core.config import Settings
    from app.evaluation.configuration import EvaluationConfiguration
    from app.evaluation.durable_llm import run_durable_evaluation
    from app.evaluation.live_llm import (
        create_opt_in_llm_client,
        live_flag_required_message,
    )

    if not isinstance(settings, Settings) or not isinstance(config, EvaluationConfiguration):
        raise EvaluationError("Evaluation config is invalid.")
    if not args.live and not args.finalize_run:
        raise EvaluationError(live_flag_required_message())
    if args.baseline:
        raise EvaluationError("Live LLM evaluation does not compare against a fixture baseline.")
    source_path = args.dataset or dataset_path()
    dataset = load_dataset(source_path)
    report = run_durable_evaluation(
        dataset,
        config,
        settings,
        output_dir,
        dataset_file=source_path,
        run_id=args.resume_run or args.finalize_run,
        finalize_only=bool(args.finalize_run),
        client_factory=create_opt_in_llm_client,
    )
    print(render_text(report))
    return EXIT_FAILED if report.summary.get("gate") == "fail" else EXIT_OK


def _evaluate_live(args: argparse.Namespace, config: object, output_dir: Path) -> int:
    if args.suite not in {"retrieval", "regression"}:
        raise EvaluationError("Live evaluation currently supports the retrieval suite only.")
    from app.evaluation.configuration import EvaluationConfiguration
    from app.rag.runtime import RagRuntime

    if not isinstance(config, EvaluationConfiguration):
        raise EvaluationError("Evaluation config is invalid.")
    settings = get_settings()
    runtime = RagRuntime.create(settings)
    try:
        dataset = load_golden_retrieval_dataset()
        source = RetrieverRankingSource(runtime.retriever, source_name="live_index")
        manifest = manifest_from_settings(settings, ranking_source=source.name, live_llm=False)
        manifest = _with_runtime_models(manifest, runtime)
        report = EvaluationRunner(
            config,
            evaluators_for_suite("retrieval", source),
            manifest,
            suites=["retrieval"],
        ).run(dataset)
    finally:
        runtime.close()
    write_reports(report, output_dir, None)
    print(render_text(report))
    return EXIT_FAILED if report.summary.get("gate") == "fail" else EXIT_OK


def _with_runtime_models(manifest: object, runtime: object) -> object:
    from dataclasses import replace

    from app.evaluation.runner import RunManifest

    if not isinstance(manifest, RunManifest):
        raise EvaluationError("Run manifest is invalid.")
    embeddings = getattr(runtime, "embeddings", None)
    reranker = getattr(runtime, "reranker", None)
    return replace(
        manifest,
        embedding_model=getattr(embeddings, "model_name", manifest.embedding_model),
        reranker_model=getattr(reranker, "model_name", manifest.reranker_model),
    )


def _retired_signatures(report: object) -> tuple[str, ...]:
    """Retired failure signatures for the run's dataset version.

    Loading the known-failure file is mandatory: a retired signature that
    reappears must be reported as a reintroduced failure rather than silently
    accepted, so the policy cannot be skipped by omitting a file.
    """

    from app.evaluation.regression import load_known_failures

    dataset = getattr(report, "dataset", {}) or {}
    version = str(dataset.get("version") or "")
    return tuple(load_known_failures(known_failures_path(version)).retired_signatures)


def _write_baseline(args: argparse.Namespace) -> int:
    settings = get_settings()
    config = load_configuration(args.config or configuration_path())
    dataset = load_dataset(args.dataset or dataset_path())
    source = CapturedRankingSource()
    manifest = manifest_from_settings(settings, ranking_source=source.name)
    report = EvaluationRunner(
        config,
        evaluators_for_suite("all", source),
        manifest,
        suites=["all"],
    ).run(dataset)
    path = args.output or baseline_path()
    write_baseline(baseline_from_report(report), path)
    print(f"wrote baseline {path.name} gate={report.summary.get('gate')}")
    return EXIT_OK if report.summary.get("gate") == "pass" else EXIT_FAILED


if __name__ == "__main__":
    raise SystemExit(main())
