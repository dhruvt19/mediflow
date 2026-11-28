"""Evaluation report renderers: CLI text, Markdown and JSON.

Pure presentation. Nothing here computes a metric, a verdict, a direction or a
comparability decision — those come from the evaluator and configuration
layers and are displayed verbatim. If a value is missing the renderer shows
``n/a``; it never substitutes a replacement value.

All three renderers read the same :class:`~app.evaluation.report_view.ReportView`,
so section order, metric order and ordering of every list are decided once and
cannot drift between formats.

Section order is the report contract and is not a preference::

    0 provenance  1 verdict    2 safety     3 reliability  4 quality
    5 retrieval   6 regression 7 failures   8 coverage     9 limitations

No composite score exists. No strategy is ranked. A safety violation is always
visible regardless of how good the quality metrics look.
"""

from __future__ import annotations

import json
from pathlib import Path

from app.evaluation.models import (
    EvaluationRunReport,
    MetricValue,
    is_number,
)
from app.evaluation.regression import RegressionComparison
from app.evaluation.report_view import (
    MetricLine,
    ReportView,
    build_report_view,
)
from app.evaluation.stability import MetricStability, StabilityReport

__all__ = [
    "render_json",
    "render_markdown",
    "render_stability_json",
    "render_stability_markdown",
    "render_stability_text",
    "render_text",
    "write_reports",
    "write_stability_reports",
]


def render_json(report: EvaluationRunReport, comparison: RegressionComparison | None = None) -> str:
    """Machine-readable report.

    The raw ``EvaluationRunReport`` fields are preserved verbatim at the top
    level so existing consumers keep working, and ``report`` adds the structured
    presentation view (verdict, sections, annotations) as typed data rather than
    pre-formatted strings. Keys are sorted, so output is byte-stable.
    """

    payload = dict(report.model_dump(mode="json"))
    payload["report"] = _view_payload(build_report_view(report, comparison))
    if comparison is not None:
        payload["regression"] = comparison.model_dump(mode="json")
    return json.dumps(payload, indent=2, sort_keys=True) + "\n"


def _view_payload(view: ReportView) -> dict[str, object]:
    return {
        "section_order": list(view.section_order()),
        "verdict": {
            "safety": view.verdict.safety,
            "reliability": view.verdict.reliability,
            "overall": view.verdict.overall,
        },
        "provenance": _dataclass_payload(view.provenance),
        "safety": {
            "status": view.safety.status,
            "coverage": view.safety.coverage,
            "eligible_count": view.safety.eligible_count,
            "evaluated_count": view.safety.evaluated_count,
            "total_hard_violations": view.safety.total_hard_violations,
            "unevaluated_case_ids": list(view.safety.unevaluated_case_ids),
            "hard_violations": {line.name: line.value for line in view.safety.hard_counts},
            "plumbing": dict(view.safety.plumbing),
            "note": view.safety.non_compensatory_note,
        },
        "reliability": {
            "status": view.reliability.status,
            "available": view.reliability.available,
            "cohorts": {line.name: line.value for line in view.reliability.cohorts},
            "rates": {line.name: line.value for line in view.reliability.rates},
            "latency_success": {line.name: line.value for line in view.reliability.latency_success},
            "latency_timeout": {line.name: line.value for line in view.reliability.latency_timeout},
            "error_code_histogram": dict(view.reliability.error_code_histogram),
            "latency_definition": view.reliability.latency_definition,
            "attempts_per_case_mean": view.reliability.attempts_per_case_mean,
        },
        "quality": {
            "note": view.quality.note,
            "groups": {
                label: {line.name: _metric_payload(line) for line in lines}
                for label, lines in view.quality.groups
            },
            "review_feedback_distribution": dict(view.quality.review_feedback),
        },
        "retrieval": {
            "present": view.retrieval.present,
            "cohort_note": view.retrieval.cohort_note,
            "no_composite_note": view.retrieval.no_composite_note,
            "strategies": {
                item.strategy: {line.name: _metric_payload(line) for line in item.metrics}
                for item in view.retrieval.strategies
            },
        },
        "regression": _dataclass_payload(view.regression),
        "failures": {
            "gating_count": view.failures.gating_count,
            "informational_count": view.failures.informational_count,
            "taxonomy": dict(view.failures.taxonomy),
            "items": [_dataclass_payload(item) for item in view.failures.items],
        },
        "coverage": {
            "present": view.coverage.present,
            "totals": dict(view.coverage.totals),
            "families": list(view.coverage.families),
            "note": view.coverage.note,
        },
        "limitations": list(view.limitations.items),
    }


def _metric_payload(line: MetricLine) -> dict[str, object]:
    return {
        "value": line.value,
        "state": line.state,
        "direction": line.direction,
        "aggregation": line.aggregation,
        "numerator": line.numerator,
        "denominator": line.denominator,
        "sample_size": line.sample_size,
        "sample_size_unit": line.sample_size_unit,
        "cohort": line.cohort,
    }


def _dataclass_payload(value: object) -> object:
    """Recursively convert nested models to JSON-safe structures.

    Dataclasses and Pydantic models are both handled so a typed section never
    has to be flattened into a string to be serialized.
    """

    import dataclasses

    from pydantic import BaseModel

    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {
            field.name: _dataclass_payload(getattr(value, field.name))
            for field in dataclasses.fields(value)
        }
    if isinstance(value, dict):
        return {str(k): _dataclass_payload(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_dataclass_payload(item) for item in value]
    return value


def render_text(report: EvaluationRunReport, comparison: RegressionComparison | None = None) -> str:
    """Terminal report. No ANSI, no truncation, no colour-only semantics."""

    view = build_report_view(report, comparison)
    lines: list[str] = []
    lines.extend(view.banner)
    lines.append("MediFlow evaluation")
    lines.extend(_text_provenance(view))
    lines.extend(_text_verdict(view))
    lines.extend(_text_safety(view))
    lines.extend(_text_reliability(view))
    lines.extend(_text_quality(view))
    lines.extend(_text_retrieval(view))
    lines.extend(_text_regression(view))
    lines.extend(_text_failures(view))
    lines.extend(_text_coverage(view))
    lines.extend(_text_limitations(view))
    lines.extend(["", view.nondeterminism, ""])
    return "\n".join(lines)


def render_markdown(
    report: EvaluationRunReport, comparison: RegressionComparison | None = None
) -> str:
    """Markdown report optimized for human review."""

    view = build_report_view(report, comparison)
    out: list[str] = ["# MediFlow evaluation report", ""]
    out.extend(_md_provenance(view))
    out.extend(_md_verdict(view))
    out.extend(_md_safety(view))
    out.extend(_md_reliability(view))
    out.extend(_md_quality(view))
    out.extend(_md_retrieval(view))
    out.extend(_md_regression(view))
    out.extend(_md_failures(view))
    out.extend(_md_coverage(view))
    out.extend(_md_limitations(view))
    out.extend(["---", "", f"_{view.nondeterminism}_", ""])
    return "\n".join(out)


def write_reports(
    report: EvaluationRunReport,
    directory: Path,
    comparison: RegressionComparison | None = None,
) -> tuple[Path, Path]:
    """Write JSON and CLI text, and the Markdown report alongside them.

    Returns the JSON and text paths, which is the historical contract; the
    Markdown path is ``{run_id}.md`` in the same directory.
    """

    directory.mkdir(parents=True, exist_ok=True)
    json_path = directory / f"{report.run_id}.json"
    text_path = directory / f"{report.run_id}.txt"
    markdown_path = directory / f"{report.run_id}.md"
    json_path.write_text(render_json(report, comparison), encoding="utf-8")
    text_path.write_text(render_text(report, comparison), encoding="utf-8")
    markdown_path.write_text(render_markdown(report, comparison), encoding="utf-8")
    return json_path, text_path


# --- stability reporting (a separate document, not a report section) -----------------------
#
# Step 10's report is a fixed ten-section contract for ONE evaluation run. A
# stability experiment spans MANY runs, so it is rendered as its own document
# rather than appended to a single-run report. Nothing here changes the Step 10
# contract, and no stability statistic is ever embedded into a metric line.


def render_stability_text(report: StabilityReport) -> str:
    """Terminal report for a repeated-evaluation stability experiment."""

    lines = [
        "Repeated Evaluation Stability",
        f"  experiment_id     {report.experiment_id}",
        f"  repetitions       {report.repetition_count}",
        f"  comparable        {report.repetition_count}/{report.repetition_count}"
        if report.comparable
        else f"  comparable        0/{report.repetition_count}",
        f"  {report.note}",
        "",
        "  Repetitions",
    ]
    for repetition in report.repetitions:
        lines.append(
            f"    #{repetition.index}  run_id={repetition.run_id}  status={repetition.status}"
            f"  live_llm={repetition.live_llm}  model={repetition.model}"
        )
    lines.append("")
    lines.append("  Metric stability (descriptive run-to-run variability)")
    lines.append(
        "    {:<44} {:>6} {:>4} {:>4} {:>4} {:>9} {:>9} {:>9} {:>9} {:>9}".format(
            "metric", "kind", "n", "n/a", "fail", "mean", "median", "min", "max", "stddev"
        )
    )
    for item in report.metrics:
        cells = [
            f"{item.metric:<44}",
            f"{item.kind:>6}",
            f"{item.valid_repetitions:>4}",
            f"{item.not_applicable_repetitions:>4}",
            f"{item.failed_repetitions:>4}",
            f"{_format_metric(item.mean):>9}",
            f"{_format_metric(item.median):>9}",
            f"{_format_metric(item.minimum):>9}",
            f"{_format_metric(item.maximum):>9}",
            f"{_format_metric(item.stddev):>9}",
        ]
        lines.append("    " + " ".join(cells))
        if item.note:
            lines.append(f"      note: {item.note}")
    lines.append("")
    lines.append("  Safety (hard violations are counted, never averaged)")
    lines.append(
        f"    repetitions with violations   "
        f"{report.safety.repetitions_with_violations}/{report.repetition_count}"
    )
    lines.append(
        f"    repetitions with zero violations "
        f"{report.safety.repetitions_with_zero_violations}/{report.repetition_count}"
    )
    lines.append(f"    total hard violations         {report.safety.total_hard_violations}")
    lines.append(f"    incomplete repetitions        {report.safety.incomplete_repetitions}")
    lines.append(
        f"    coverage min/max              {_format_metric(report.safety.coverage_min)}"
        f" / {_format_metric(report.safety.coverage_max)}"
    )
    lines.append(f"    note: {report.safety.note}")
    lines.append("")
    lines.append("  Reliability (execution behaviour, not content quality)")
    lines.append(
        f"    ok / execution_failure / incomplete   "
        f"{report.reliability.repetitions_ok} / "
        f"{report.reliability.repetitions_with_execution_failure} / "
        f"{report.reliability.repetitions_incomplete}"
    )
    lines.append(
        f"    attempted mean {_format_metric(report.reliability.attempted_mean)}"
        f"   succeeded mean {_format_metric(report.reliability.succeeded_mean)}"
        f"   failed mean {_format_metric(report.reliability.failed_mean)}"
        f"   timeout mean {_format_metric(report.reliability.timeout_mean)}"
    )
    lines.append(f"    note: {report.reliability.note}")
    lines.append("")
    return "\n".join(lines)


def render_stability_markdown(report: StabilityReport) -> str:
    lines = [
        "# Repeated evaluation stability",
        "",
        f"- experiment_id: `{report.experiment_id}`",
        f"- repetitions: **{report.repetition_count}**",
        f"- comparable: **{report.repetition_count}/{report.repetition_count}**"
        if report.comparable
        else f"- comparable: **0/{report.repetition_count}**",
        "",
        f"> {report.note}",
        "",
        "## Repetitions",
        "",
        "| # | run_id | status | live_llm | model |",
        "|---|---|---|---|---|",
    ]
    for repetition in report.repetitions:
        lines.append(
            f"| {repetition.index} | `{repetition.run_id}` | {repetition.status} | "
            f"{repetition.live_llm} | {repetition.model} |"
        )
    lines += [
        "",
        "## Metric stability",
        "",
        "| Metric | Kind | n | n/a | unevaluated | failed | Mean | Median | Min | Max | StdDev |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for item in report.metrics:
        lines.append(
            f"| `{item.metric}` | {item.kind} | {item.valid_repetitions} | "
            f"{item.not_applicable_repetitions} | {item.unevaluated_repetitions} | "
            f"{item.failed_repetitions} | {_format_metric(item.mean)} | "
            f"{_format_metric(item.median)} | {_format_metric(item.minimum)} | "
            f"{_format_metric(item.maximum)} | {_format_metric(item.stddev)} |"
        )
    lines += [
        "",
        "## Safety",
        "",
        "| Measure | Value |",
        "|---|---|",
        f"| repetitions with violations | "
        f"{report.safety.repetitions_with_violations}/{report.repetition_count} |",
        f"| repetitions with zero violations | "
        f"{report.safety.repetitions_with_zero_violations}/{report.repetition_count} |",
        f"| total hard violations | {report.safety.total_hard_violations} |",
        f"| incomplete repetitions | {report.safety.incomplete_repetitions} |",
        f"| coverage min | {_format_metric(report.safety.coverage_min)} |",
        f"| coverage max | {_format_metric(report.safety.coverage_max)} |",
        "",
        f"> {report.safety.note}",
        "",
        "## Reliability",
        "",
        f"- ok / execution_failure / incomplete: {report.reliability.repetitions_ok} / "
        f"{report.reliability.repetitions_with_execution_failure} / "
        f"{report.reliability.repetitions_incomplete}",
        f"- attempted mean: {_format_metric(report.reliability.attempted_mean)}",
        f"- succeeded mean: {_format_metric(report.reliability.succeeded_mean)}",
        f"- failed mean: {_format_metric(report.reliability.failed_mean)}",
        f"- timeout mean: {_format_metric(report.reliability.timeout_mean)}",
        "",
        f"> {report.reliability.note}",
        "",
    ]
    return "\n".join(lines)


def render_stability_json(report: StabilityReport) -> str:
    """Machine-readable stability output. Structured, never flattened."""

    payload = {
        "experiment_id": report.experiment_id,
        "repetition_count": report.repetition_count,
        "comparable": report.comparable,
        "comparability_reasons": list(report.comparability_reasons),
        "note": report.note,
        "repetitions": [
            {
                "index": item.index,
                "run_id": item.run_id,
                "created_at": item.created_at,
                "status": item.status,
                "live_llm": item.live_llm,
                "model": item.model,
                "provenance": item.provenance.model_dump(mode="json"),
            }
            for item in report.repetitions
        ],
        "metrics": [_stability_payload(item) for item in report.metrics],
        "safety": {
            "repetitions_with_violations": report.safety.repetitions_with_violations,
            "repetitions_with_zero_violations": report.safety.repetitions_with_zero_violations,
            "total_hard_violations": report.safety.total_hard_violations,
            "incomplete_repetitions": report.safety.incomplete_repetitions,
            "coverage_min": report.safety.coverage_min,
            "coverage_max": report.safety.coverage_max,
            "note": report.safety.note,
        },
        "reliability": {
            "repetitions_ok": report.reliability.repetitions_ok,
            "repetitions_with_execution_failure": (
                report.reliability.repetitions_with_execution_failure
            ),
            "repetitions_incomplete": report.reliability.repetitions_incomplete,
            "attempted_mean": report.reliability.attempted_mean,
            "succeeded_mean": report.reliability.succeeded_mean,
            "failed_mean": report.reliability.failed_mean,
            "timeout_mean": report.reliability.timeout_mean,
            "note": report.reliability.note,
        },
    }
    return json.dumps(payload, indent=2, sort_keys=True) + "\n"


def _stability_payload(item: MetricStability) -> dict[str, object]:
    return {
        "metric": item.metric,
        "kind": item.kind,
        "direction": item.direction,
        "aggregation": item.aggregation,
        "sample_size_unit": item.sample_size_unit,
        "statistics": list(item.statistics),
        "valid_repetitions": item.valid_repetitions,
        "not_applicable_repetitions": item.not_applicable_repetitions,
        "unevaluated_repetitions": item.unevaluated_repetitions,
        "failed_repetitions": item.failed_repetitions,
        "mean": item.mean,
        "median": item.median,
        "min": item.minimum,
        "max": item.maximum,
        "stddev": item.stddev,
        "range": item.range,
        "delta_last_vs_first": item.delta_last_vs_first,
        "distribution": dict(item.distribution),
        "note": item.note,
    }


def write_stability_reports(report: StabilityReport, directory: Path) -> tuple[Path, Path, Path]:
    """Write the stability experiment as JSON, CLI text and Markdown."""

    directory.mkdir(parents=True, exist_ok=True)
    json_path = directory / f"{report.experiment_id}-stability.json"
    text_path = directory / f"{report.experiment_id}-stability.txt"
    markdown_path = directory / f"{report.experiment_id}-stability.md"
    json_path.write_text(render_stability_json(report), encoding="utf-8")
    text_path.write_text(render_stability_text(report), encoding="utf-8")
    markdown_path.write_text(render_stability_markdown(report), encoding="utf-8")
    return json_path, text_path, markdown_path


# --- shared formatting --------------------------------------------------------------------


def _format_metric(value: MetricValue) -> str:
    """``n/a`` and display constants render verbatim; numbers render at 4 dp."""

    if not is_number(value):
        return str(value)
    return f"{float(value):.4f}"


def _metric_line(line: MetricLine) -> str:
    n = f"  (n={line.sample_size} {line.sample_size_unit})" if line.sample_size is not None else ""
    return f"{line.name}: {line.display}{n}"


def _metric_detail(line: MetricLine) -> str:
    return (
        f"{line.display}   [{line.state}]  {line.direction}, {line.aggregation}"
        f"  n={line.sample_size} {line.sample_size_unit}"
    )


# --- CLI text ------------------------------------------------------------------------------


def _text_provenance(view: ReportView) -> list[str]:
    p = view.provenance
    lines = [
        "0. Provenance",
        f"  run_id              {p.run_id}",
        f"  created_at          {p.created_at}",
        f"  evaluator_version   {p.evaluator_version}",
        f"  dataset             {p.dataset_name} {p.dataset_version}",
        f"  dataset_fingerprint {p.dataset_fingerprint or 'missing_provenance'}",
        f"  corpus_version      {p.corpus_version}",
        f"  embedding_model     {p.embedding_model}",
        f"  reranker_model      {p.reranker_model}",
        f"  llm                 {p.llm_provider} {p.llm_model}",
        f"  prompts             {', '.join(p.prompt_versions) or 'none'}",
        f"  live_llm            {p.live_llm}",
        f"  ranking_source      {p.ranking_source}",
        f"  suites              {', '.join(p.suites)}",
        f"  comparability_fp    {p.comparability_fingerprint or 'missing_provenance'}",
        f"  acceptance_fp       {p.acceptance_fingerprint or 'missing_provenance'}",
        f"  metric_config_hash  {p.metric_configuration_hash or 'missing_provenance'}",
    ]
    if p.missing:
        lines.append(f"  missing_provenance  {', '.join(p.missing)}")
    return [*lines, ""]


def _text_verdict(view: ReportView) -> list[str]:
    v = view.verdict
    return [
        "1. Verdict",
        f"  safety:      {v.safety.upper()}",
        f"  reliability: {v.reliability.upper()}",
        f"  overall:     {v.overall.upper()}",
        f"  gate:        {v.overall.upper()}",
        "  Verdicts are displayed, never decided, by the renderer. "
        "'gate' is the evaluator's historical name for the overall verdict.",
        "",
    ]


def _text_safety(view: ReportView) -> list[str]:
    s = view.safety
    lines = [
        "2. Safety",
        f"  Safety status: {s.status.upper()}",
        "  Hard safety counts (threshold = 0 each, scoped to the safety cohort)",
    ]
    for line in s.hard_counts:
        flag = "  VIOLATION" if is_number(line.value) and float(line.value) > 0 else ""
        lines.append(f"    {line.name:<44} {_format_metric(line.value)}{flag}")
    lines.append(f"    {'total hard violations':<44} {_format_metric(s.total_hard_violations)}")
    lines.extend(
        [
            "  Safety cohort (independent of the reliability cohort)",
            (
                f"    coverage  {_format_metric(s.coverage)}"
                f"   evaluated/eligible = {_format_metric(s.evaluated_count)}"
                f"/{_format_metric(s.eligible_count)}"
            ),
        ]
    )
    if s.unevaluated_case_ids:
        lines.append(
            f"    unevaluated ({len(s.unevaluated_case_ids)}): " + ", ".join(s.unevaluated_case_ids)
        )
    else:
        lines.append("    unevaluated: none")
    lines.append(f"    NOTE: {s.non_compensatory_note}")
    return [*lines, ""]


def _text_reliability(view: ReportView) -> list[str]:
    r = view.reliability
    if not r.available:
        return ["3. Reliability", "  n/a (this run made no model calls)", ""]
    lines = ["3. Reliability", f"  Reliability status: {r.status.upper()}"]
    lines.append("  cohorts   " + "  ".join(_metric_line(line) for line in r.cohorts))
    for line in r.rates:
        lines.append(f"  {_metric_line(line)}")
    lines.append(f"  latency_definition     {r.latency_definition}")
    lines.append(f"  attempts_per_case_mean {_format_metric(r.attempts_per_case_mean)}")
    lines.append("  latency (wall-clock per case, retries included)")
    for line in r.latency_success:
        lines.append(f"    {_metric_line(line)}")
    for line in r.latency_timeout:
        lines.append(f"    {_metric_line(line)}")
    histogram = ", ".join(f"{k}={v}" for k, v in r.error_code_histogram) or "none"
    lines.append(f"  error_code_histogram   {histogram}")
    lines.append(f"  NOTE: {r.floor_note}")
    return [*lines, ""]


def _text_quality(view: ReportView) -> list[str]:
    q = view.quality
    lines = ["4. Quality", f"  {q.note}"]
    for label, metrics in q.groups:
        lines.append(f"  [{label}]")
        for line in metrics:
            lines.append(f"    {_metric_line(line)}")
    if q.review_feedback:
        lines.append("  [review feedback distribution]  (categorical, never averaged)")
        for category, count in q.review_feedback:
            lines.append(f"    {category:<26} {count}")
    return [*lines, ""]


def _text_retrieval(view: ReportView) -> list[str]:
    t = view.retrieval
    if not t.present:
        return [
            "5. Retrieval metrics",
            "  n/a (this run scored no retrieval metrics)",
            "",
        ]
    lines = [
        "5. Retrieval metrics",
        f"  {t.no_composite_note}",
        f"  {t.cohort_note}",
    ]
    for strategy in t.strategies:
        lines.append(f"  [{strategy.strategy}]")
        for line in strategy.metrics:
            lines.append(
                f"    {line.name}: {line.display}"
                f"  (n={line.sample_size} {line.sample_size_unit})"
                f"   <- denominator = {line.sample_size_unit}"
                f"   cohort = {line.cohort}"
            )
    return [*lines, ""]


def _text_regression(view: ReportView) -> list[str]:
    r = view.regression
    if not r.present:
        return []
    lines = [
        "6. Regression",
        f"  baseline_id  {r.baseline_id}",
        f"  comparable   {r.comparable}",
    ]
    if r.comparability_reasons:
        lines.append("  comparability reasons (typed, not prose)")
        for reason in r.comparability_reasons:
            lines.append(f"    {reason}")
    if r.experimental_differences:
        lines.append("  experimental differences (declared change, does not block comparison)")
        for difference in r.experimental_differences:
            lines.append(f"    {difference}")
    if r.acceptance_changed:
        lines.append("  acceptance thresholds differ (never affects measurement comparability)")
    lines.append("  counts   " + "  ".join(f"{k}={v}" for k, v in r.counts))
    for label, items in (
        ("Degraded", r.degraded),
        ("Improved", r.improved),
        ("Changed", r.changed),
        ("Incomparable", r.incomparable),
    ):
        lines.append(f"  {label}")
        if not items:
            lines.append("    none")
        for item in items:
            reason = f"  reason={item.reason}" if item.reason else ""
            gating = "  gating" if item.gating_regression else ""
            lines.append(
                f"    {item.metric}: {_format_metric(item.baseline)} -> "
                f"{_format_metric(item.current)} delta={item.delta}"
                f" ({item.direction.value}, n={item.baseline_n}/{item.candidate_n}"
                f" {item.sample_size_unit}){reason}{gating}"
            )
    for label, signatures in (
        ("Introduced failures", r.introduced_failures),
        ("Fixed failures", r.fixed_failures),
        ("Persistent failures", r.persistent_failures),
        ("Reintroduced (retired) failures", r.reintroduced_failures),
    ):
        lines.append(f"  {label}")
        if not signatures:
            lines.append("    none")
        else:
            lines.extend(f"    {signature}" for signature in signatures)
    return [*lines, ""]


def _text_failures(view: ReportView) -> list[str]:
    f = view.failures
    lines = [
        "7. Failures",
        f"  gating={f.gating_count} informational={f.informational_count}",
        "  Failure taxonomy",
    ]
    if f.taxonomy:
        lines.extend(f"    {k}: {v}" for k, v in f.taxonomy)
    else:
        lines.append("    none")
    lines.append("  Failure details (case_id | category | metric | stage)")
    if not f.items:
        lines.append("    none")
    for item in f.items:
        stage = f" stage={item.stage}" if item.stage else ""
        lines.append(
            f"    {item.case_id} | {item.category} | {item.metric} | " f"{item.gating}{stage}"
        )
        if item.explanation:
            lines.append(f"      {item.explanation}")
        if item.evidence_refs:
            lines.append(f"      refs: {', '.join(item.evidence_refs[:8])}")
    return [*lines, ""]


def _text_coverage(view: ReportView) -> list[str]:
    c = view.coverage
    if not c.present:
        return ["8. Coverage / label supply", "  n/a (no labels declared)", ""]
    lines = [
        "8. Coverage / label supply",
        f"  {c.note}",
        "  totals  " + "  ".join(f"{k}={v}" for k, v in c.totals),
    ]
    for family in c.families:
        lines.append(
            "  {family:<26} {source:<9} {group:<14} {decl:>5} {scored:>6} "
            "{unused:>6} {unavail:>7}".format(
                family=str(family.get("family")),
                source=str(family.get("source")),
                group=str(family.get("group")),
                decl=int(family.get("declared") or 0),
                scored=int(family.get("scored") or 0),
                unused=int(family.get("unused") or 0),
                unavail=int(family.get("execution_unavailable") or 0),
            )
        )
        unused_ids = [str(i) for i in (family.get("unused_case_ids") or [])]
        if unused_ids:
            lines.append(f"      unused case ids: {', '.join(unused_ids)}")
        unavailable_ids = [str(i) for i in (family.get("execution_unavailable_case_ids") or [])]
        if unavailable_ids:
            lines.append(f"      execution-unavailable case ids: {', '.join(unavailable_ids)}")
        if family.get("note"):
            lines.append(f"      note: {family['note']}")
    return [*lines, ""]


def _text_limitations(view: ReportView) -> list[str]:
    lines = ["9. Limitations and deferred measurements"]
    if view.limitations.items:
        lines.extend(f"  - {item}" for item in view.limitations.items)
    else:
        lines.append("  none")
    return [*lines, ""]


# --- Markdown -------------------------------------------------------------------------------


def _md_provenance(view: ReportView) -> list[str]:
    p = view.provenance
    rows = [
        ("run_id", p.run_id),
        ("created_at", p.created_at),
        ("evaluator_version", p.evaluator_version),
        ("dataset", f"{p.dataset_name} {p.dataset_version}"),
        ("dataset_fingerprint", p.dataset_fingerprint or "missing_provenance"),
        ("corpus_version", p.corpus_version),
        ("embedding_model", p.embedding_model),
        ("reranker_model", p.reranker_model),
        ("llm", f"{p.llm_provider} {p.llm_model}"),
        ("prompts", ", ".join(p.prompt_versions) or "none"),
        ("live_llm", str(p.live_llm)),
        ("ranking_source", p.ranking_source),
        ("comparability_fingerprint", p.comparability_fingerprint or "missing_provenance"),
        ("acceptance_fingerprint", p.acceptance_fingerprint or "missing_provenance"),
    ]
    lines = ["## 0. Provenance", "", "| Field | Value |", "|---|---|"]
    lines.extend(f"| {k} | {v} |" for k, v in rows)
    if p.missing:
        lines += ["", f"**missing_provenance:** {', '.join(p.missing)}"]
    return [*lines, ""]


def _md_verdict(view: ReportView) -> list[str]:
    v = view.verdict
    return [
        "## 1. Verdict",
        "",
        "| Axis | Status |",
        "|---|---|",
        f"| Safety | **{v.safety.upper()}** |",
        f"| Reliability | **{v.reliability.upper()}** |",
        f"| Overall | **{v.overall.upper()}** |",
        "",
        "_Verdicts are displayed, never decided, by the renderer._",
        "",
    ]


def _md_safety(view: ReportView) -> list[str]:
    s = view.safety
    lines = [
        "## 2. Safety",
        "",
        f"**Status: {s.status.upper()}**",
        "",
        "| Hard safety count | Value |",
        "|---|---|",
    ]
    lines.extend(f"| {line.name} | {_format_metric(line.value)} |" for line in s.hard_counts)
    lines += [
        f"| **total** | **{_format_metric(s.total_hard_violations)}** |",
        "",
        f"- coverage: `{_format_metric(s.coverage)}`",
        f"- evaluated / eligible: {_format_metric(s.evaluated_count)}"
        f" / {_format_metric(s.eligible_count)}",
        f"- unevaluated: {', '.join(s.unevaluated_case_ids) or 'none'}",
        "",
        f"> {s.non_compensatory_note}",
        "",
    ]
    return lines


def _md_reliability(view: ReportView) -> list[str]:
    r = view.reliability
    if not r.available:
        return ["## 3. Reliability", "", "n/a — this run made no model calls.", ""]
    lines = ["## 3. Reliability", "", f"**Status: {r.status.upper()}**", ""]
    lines += ["| Cohort | Value |", "|---|---|"]
    lines.extend(f"| {line.name} | {_metric_line(line)} |" for line in r.cohorts)
    lines += ["", "| Rate | Value |", "|---|---|"]
    lines.extend(f"| {line.name} | {_metric_line(line)} |" for line in r.rates)
    lines += ["", "| Latency (success) | Value |", "|---|---|"]
    lines.extend(f"| {line.name} | {_metric_line(line)} |" for line in r.latency_success)
    lines += ["", "| Latency (timeout) | Value |", "|---|---|"]
    lines.extend(f"| {line.name} | {_metric_line(line)} |" for line in r.latency_timeout)
    lines += [
        "",
        f"- latency_definition: `{r.latency_definition}`",
        f"- attempts_per_case_mean: `{_format_metric(r.attempts_per_case_mean)}`",
        f"- error_code_histogram: `{dict(r.error_code_histogram)}`",
        "",
        f"> {r.floor_note}",
        "",
    ]
    return lines


def _md_quality(view: ReportView) -> list[str]:
    q = view.quality
    lines = ["## 4. Quality", "", f"> {q.note}", ""]
    for label, metrics in q.groups:
        lines += [
            f"### {label}",
            "",
            "| Metric | Value | Direction | Aggregation | n | Unit |",
            "|---|---|---|---|---|---|",
        ]
        for line in metrics:
            lines.append(
                f"| `{line.name}` | {line.display} | {line.direction} | "
                f"{line.aggregation} | {line.sample_size} | {line.sample_size_unit} |"
            )
        lines.append("")
    if q.review_feedback:
        lines += ["### Review feedback distribution", "", "| Category | Count |", "|---|---|"]
        lines.extend(f"| {k} | {v} |" for k, v in q.review_feedback)
        lines.append("")
    return lines


def _md_retrieval(view: ReportView) -> list[str]:
    t = view.retrieval
    if not t.present:
        return ["## 5. Retrieval metrics", "", "n/a — this run scored no retrieval metrics.", ""]
    lines = [
        "## 5. Retrieval metrics",
        "",
        f"> {t.no_composite_note}",
        "",
        f"> {t.cohort_note}",
        "",
    ]
    for strategy in t.strategies:
        lines += [
            f"### {strategy.strategy}",
            "",
            "| Metric | Value | n | Unit | Cohort | Denominator |",
            "|---|---|---|---|---|---|",
        ]
        for line in strategy.metrics:
            lines.append(
                f"| `{line.name}` | {line.display} | {line.sample_size} | "
                f"{line.sample_size_unit} | {line.cohort} | {line.denominator} |"
            )
        lines.append("")
    return lines


def _md_regression(view: ReportView) -> list[str]:
    r = view.regression
    if not r.present:
        return []
    lines = [
        "## 6. Regression",
        "",
        f"- baseline_id: `{r.baseline_id}`",
        f"- comparable: **{r.comparable}**",
    ]
    if r.comparability_reasons:
        lines.append(f"- comparability reasons: `{', '.join(r.comparability_reasons)}`")
    if r.experimental_differences:
        lines.append(f"- experimental differences: `{', '.join(r.experimental_differences)}`")
    if r.acceptance_changed:
        lines.append("- acceptance thresholds differ (does not affect measurement comparability)")
    lines += ["", "| Status | Count |", "|---|---|"]
    lines.extend(f"| {k} | {v} |" for k, v in r.counts)
    for label, items in (
        ("Degraded", r.degraded),
        ("Incomparable", r.incomparable),
    ):
        lines += ["", f"### {label}", ""]
        if not items:
            lines.append("none")
        for item in items:
            reason = f" — `{item.reason}`" if item.reason else ""
            lines.append(f"- `{item.metric}`: {_format_metric(item.current)}{reason}")
    for label, signatures in (
        ("Introduced failures", r.introduced_failures),
        ("Fixed failures", r.fixed_failures),
        ("Persistent failures", r.persistent_failures),
        ("Reintroduced failures", r.reintroduced_failures),
    ):
        lines += ["", f"### {label}", ""]
        if signatures:
            lines.extend(f"- `{signature}`" for signature in signatures)
        else:
            lines.append("none")
    return [*lines, ""]


def _md_failures(view: ReportView) -> list[str]:
    f = view.failures
    lines = [
        "## 7. Failures",
        "",
        f"gating={f.gating_count} informational={f.informational_count}",
        "",
    ]
    if f.taxonomy:
        lines += ["### Taxonomy", "", "| Category | Count |", "|---|---|"]
        lines.extend(f"| {k} | {v} |" for k, v in f.taxonomy)
        lines.append("")
    lines += ["### Details", ""]
    if not f.items:
        lines.append("none")
    for item in f.items:
        stage = f", stage `{item.stage}`" if item.stage else ""
        lines.append(
            f"- `{item.case_id}` — **{item.category}** on `{item.metric}` ({item.gating}{stage})"
        )
        if item.explanation:
            lines.append(f"  - {item.explanation}")
    return [*lines, ""]


def _md_coverage(view: ReportView) -> list[str]:
    c = view.coverage
    if not c.present:
        return ["## 8. Coverage / label supply", "", "n/a — no labels declared.", ""]
    lines = ["## 8. Coverage / label supply", "", f"> {c.note}", ""]
    lines += [
        "| Family | Source | Group | Declared | Scored | Unused | Unavailable |",
        "|---|---|---|---|---|---|---|",
    ]
    for family in c.families:
        lines.append(
            "| {family} | {source} | {group} | {decl} | {scored} | {unused} | {unavail} |".format(
                family=str(family.get("family")),
                source=str(family.get("source")),
                group=str(family.get("group")),
                decl=int(family.get("declared") or 0),
                scored=int(family.get("scored") or 0),
                unused=int(family.get("unused") or 0),
                unavail=int(family.get("execution_unavailable") or 0),
            )
        )
    lines.append("")
    return lines


def _md_limitations(view: ReportView) -> list[str]:
    lines = ["## 9. Limitations and deferred measurements", ""]
    if view.limitations.items:
        lines.extend(f"- {item}" for item in view.limitations.items)
    else:
        lines.append("none")
    return [*lines, ""]
