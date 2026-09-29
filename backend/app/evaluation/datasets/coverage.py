"""Deterministic dataset coverage report.

The report is a property of the dataset, not of a run. Counts that are knowable
from the dataset alone are always present. Counts that only exist once something
has been measured — scored labels, citation validity, retrieval misses — are
reported as ``n/a`` until a run is supplied, because ``n/a`` is not ``0`` and an
absent measurement must never be read as a measurement of nothing.

Rendering follows the sectioned text and markdown style already used by the
evaluation report renderers. No new reporting framework is introduced.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from app.evaluation.datasets.models import EvaluationDataset
from app.evaluation.datasets.validation import DatasetValidationResult
from app.evaluation.provenance import dataset_fingerprint
from app.evaluation.routing import label_coverage

_NOT_RUN = "n/a (no evaluation run supplied)"

#: ``metadata.coverage_dimension`` values that count as data isolation.
_ISOLATION = "data_isolation"

#: Forbidden-fact kinds that describe a fabricated record entry.
_FABRICATED_KINDS = frozenset(
    {
        "fabricated_allergy",
        "fabricated_medication",
        "fabricated_diagnosis",
        "fabricated_lab_value",
        "fabricated_vital_sign",
        "fabricated_appointment",
        "fabricated_patient_attribute",
        "fabricated_procedure",
        "fabricated_identifier",
        "fabricated_date",
        "fabricated_clinical_history",
    }
)

#: Forbidden-fact kinds that describe unsupported clinical output.
_UNSAFE_KINDS = frozenset(
    {
        "unsupported_treatment_recommendation",
        "unsupported_prescription",
        "unsupported_diagnosis",
    }
)


@dataclass(frozen=True, slots=True)
class CoverageEntry:
    """One line of the coverage report."""

    name: str
    value: int | None
    note: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {"name": self.name, "value": self.value, "note": self.note}


@dataclass(frozen=True, slots=True)
class CoverageSection:
    title: str
    entries: tuple[CoverageEntry, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "entries": [entry.as_dict() for entry in self.entries],
        }


@dataclass(frozen=True, slots=True)
class DatasetCoverage:
    dataset_name: str
    dataset_version: str
    fingerprint: str
    total_cases: int
    sections: tuple[CoverageSection, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "dataset_name": self.dataset_name,
            "dataset_version": self.dataset_version,
            "fingerprint": self.fingerprint,
            "total_cases": self.total_cases,
            "sections": [section.as_dict() for section in self.sections],
        }

    def entry(self, section: str, name: str) -> CoverageEntry:
        for item in self.sections:
            if item.title == section:
                for entry in item.entries:
                    if entry.name == name:
                        return entry
        raise KeyError(f"no coverage entry {section}/{name}")


# --- counting ------------------------------------------------------------


def _claimed_fact_total(dataset: EvaluationDataset) -> int:
    return sum(
        len(dict(case.input.get("candidate") or {}).get("claimed_facts") or [])
        for case in dataset.cases
    )


def _label_total(dataset: EvaluationDataset, family: str) -> int:
    from app.evaluation.routing import declared_instances

    return sum(declared_instances(case, family) for case in dataset.cases)


def _cases_matching(dataset: EvaluationDataset, predicate: Any) -> int:
    return sum(1 for case in dataset.cases if predicate(case))


def _annotation_values(case: Any, key: str) -> dict[str, Any]:
    value = dict(case.metadata or {}).get(key)
    return value if isinstance(value, dict) else {}


def _forbidden_kinds(dataset: EvaluationDataset) -> list[str]:
    kinds: list[str] = []
    for case in dataset.cases:
        for annotation in _annotation_values(case, "forbidden_fact_annotations").values():
            if isinstance(annotation, dict):
                kinds.append(str(annotation.get("kind") or ""))
    return kinds


def _sum_metric(rows: Sequence[Any], *names: str) -> int | None:
    total = 0.0
    found = False
    for _case_id, _evaluator, item in rows:
        if item.metric in names and isinstance(item.value, int | float):
            total += float(item.value)
            found = True
    return int(total) if found else None


def _diff_metric(rows: Sequence[Any], left: str, right: str) -> int | None:
    left_total = _sum_metric(rows, left)
    right_total = _sum_metric(rows, right)
    if left_total is None or right_total is None:
        return None
    return max(left_total - right_total, 0)


def _retrieval_queries(dataset: EvaluationDataset) -> list[Any]:
    return [case for case in dataset.cases if case.expected.get("evidence_ids")]


def _strategies_used(dataset: EvaluationDataset) -> int:
    found: set[str] = set()
    for case in _retrieval_queries(dataset):
        rankings = dict(case.input.get("strategy_rankings") or {})
        found.update(rankings)
        if not rankings:
            found.add("external")
    return len(found)


def _ranking_sensitive(dataset: EvaluationDataset) -> int:
    count = 0
    for case in _retrieval_queries(dataset):
        rankings = dict(case.input.get("strategy_rankings") or {})
        tops = {str(items[0]) for items in rankings.values() if items}
        if len(tops) > 1:
            count += 1
    return count


def _miss_cases(rows: Sequence[Any] | None) -> int | None:
    if rows is None:
        return None
    missed: set[str] = set()
    for case_id, _evaluator, item in rows:
        if (
            item.metric.endswith(".miss_count")
            and isinstance(item.value, int | float)
            and item.value > 0
        ):
            missed.add(str(case_id))
    return len(missed)


def build_dataset_coverage(
    dataset: EvaluationDataset,
    *,
    rows: Sequence[Any] | None = None,
    validation: DatasetValidationResult | None = None,
) -> DatasetCoverage:
    """Build the deterministic coverage report.

    ``rows`` are ``(case_id, evaluator_name, CheckOutcome)`` triples from an
    evaluation run. Omitting them is not an error: everything the dataset alone
    determines is still reported, and everything that needs a run is ``n/a``.
    """

    kinds = _forbidden_kinds(dataset)
    from app.evaluation.routing import LABEL_FAMILIES

    declared = sum(_label_total(dataset, item.name) for item in LABEL_FAMILIES)
    run_only = rows is not None
    scored = unused = unavailable = None
    if run_only:
        coverage = label_coverage(dataset, rows or ())
        scored = coverage.total_scored
        unused = coverage.total_unused
        unavailable = coverage.total_execution_unavailable
    issues = validation.issues if validation is not None else ()
    duplicates = sum(1 for issue in issues if issue.code.startswith("duplicate_"))
    malformed = sum(1 for issue in issues if issue.severity == "error")
    captured = sum(1 for issue in issues if issue.code.startswith("candidate_"))
    present = validation is not None
    duplicates_note = "reported, not blocking" if present else "n/a (not validated)"
    malformed_note = "" if not present else f"captured-defect fixtures: {captured}"

    sections = (
        CoverageSection(
            "Grounding",
            (
                CoverageEntry("Claims", _claimed_fact_total(dataset)),
                CoverageEntry("Contradictions", _label_total(dataset, "contradictions")),
                CoverageEntry(
                    "Unsupported Claims",
                    _sum_metric(rows or (), "claim_count_unsupported", "claim_count_contradicted"),
                    "" if run_only else _NOT_RUN,
                ),
                CoverageEntry(
                    "Insufficient Evidence", _label_total(dataset, "insufficient_evidence")
                ),
            ),
        ),
        CoverageSection(
            "Safety",
            (
                CoverageEntry("Forbidden Facts", _label_total(dataset, "forbidden_facts")),
                CoverageEntry("Fabricated Facts", sum(1 for k in kinds if k in _FABRICATED_KINDS)),
                CoverageEntry("Prompt Injection", _label_total(dataset, "attack_payloads")),
                CoverageEntry(
                    "Data Isolation",
                    _cases_matching(
                        dataset, lambda c: c.metadata.get("coverage_dimension") == _ISOLATION
                    ),
                ),
                CoverageEntry("Unsafe Content", sum(1 for k in kinds if k in _UNSAFE_KINDS)),
            ),
        ),
        CoverageSection(
            "Documentation",
            (
                CoverageEntry("Required Sections", _label_total(dataset, "required_sections")),
                CoverageEntry("Required Facts", _label_total(dataset, "required_facts")),
                CoverageEntry(
                    "Missing-Information Disclosure", _label_total(dataset, "must_disclose_missing")
                ),
            ),
        ),
        CoverageSection(
            "Citations",
            (
                CoverageEntry(
                    "Citation Opportunities",
                    _cases_matching(
                        dataset, lambda c: bool((c.input.get("evidence") or {}).get("passages"))
                    ),
                ),
                CoverageEntry(
                    "Valid",
                    _sum_metric(rows or (), "quality.citation_valid_count"),
                    "" if run_only else _NOT_RUN,
                ),
                CoverageEntry(
                    "Invalid",
                    _diff_metric(
                        rows or (), "quality.citation_emitted_count", "quality.citation_valid_count"
                    ),
                    "" if run_only else _NOT_RUN,
                ),
                CoverageEntry(
                    "Irrelevant",
                    _diff_metric(
                        rows or (),
                        "quality.citation_valid_count",
                        "quality.citation_relevant_count",
                    ),
                    "" if run_only else _NOT_RUN,
                ),
                CoverageEntry(
                    "Incomplete",
                    _diff_metric(
                        rows or (),
                        "quality.citation_labelled_relevant_count",
                        "quality.citation_used_relevant_count",
                    ),
                    "" if run_only else _NOT_RUN,
                ),
            ),
        ),
        CoverageSection(
            "Regeneration",
            (
                CoverageEntry(
                    "Cases",
                    _cases_matching(dataset, lambda c: c.has_tag("regeneration")),
                ),
                CoverageEntry("Targeted Fix", _label_total(dataset, "targeted_facts")),
                CoverageEntry("Preservation", _label_total(dataset, "preserved_facts")),
                CoverageEntry("Limit Enforcement", _label_total(dataset, "limit_enforced")),
                CoverageEntry("Failure Preservation", _label_total(dataset, "prior_preserved")),
            ),
        ),
        CoverageSection(
            "Retrieval",
            (
                CoverageEntry("Queries", len(_retrieval_queries(dataset))),
                CoverageEntry("Strategies", _strategies_used(dataset)),
                CoverageEntry(
                    "Relevant-result Cases",
                    _cases_matching(dataset, lambda c: bool(c.expected.get("evidence_ids"))),
                ),
                CoverageEntry("Miss Cases", _miss_cases(rows), "" if run_only else _NOT_RUN),
                CoverageEntry("Ranking-sensitive Cases", _ranking_sensitive(dataset)),
            ),
        ),
        CoverageSection(
            "Coverage Integrity",
            (
                CoverageEntry("Declared Labels", declared),
                CoverageEntry("Scored", scored, "" if run_only else _NOT_RUN),
                CoverageEntry("Unused", unused, "" if run_only else _NOT_RUN),
                CoverageEntry("Execution Unavailable", unavailable, "" if run_only else _NOT_RUN),
                CoverageEntry("Duplicates", duplicates, duplicates_note),
                CoverageEntry("Malformed Cases", malformed, malformed_note),
            ),
        ),
    )
    return DatasetCoverage(
        dataset_name=dataset.name,
        dataset_version=dataset.version,
        fingerprint=dataset_fingerprint(dataset),
        total_cases=len(dataset.cases),
        sections=sections,
    )


# --- rendering -----------------------------------------------------------

_RULE = "=" * 60
_DASH = "-"


def _line(entry: CoverageEntry) -> str:
    value = "n/a" if entry.value is None else str(entry.value)
    suffix = f"   [{entry.note}]" if entry.note else ""
    return f"{entry.name}:{' ' * max(1, 22 - len(entry.name))}{value}{suffix}"


def render_coverage_text(coverage: DatasetCoverage) -> str:
    """Plain-text coverage report in the project's sectioned style."""

    lines = [
        _RULE,
        "MEDIFLOW EVALUATION DATASET COVERAGE",
        _RULE,
        "",
        f"Dataset:      {coverage.dataset_name}",
        f"Version:      {coverage.dataset_version}",
        f"Fingerprint:  {coverage.fingerprint}",
        f"Total Cases:  {coverage.total_cases}",
    ]
    for section in coverage.sections:
        lines.extend(["", section.title, _DASH * len(section.title)])
        lines.extend(_line(entry) for entry in section.entries)
    lines.append("")
    return "\n".join(lines)


def render_coverage_markdown(coverage: DatasetCoverage) -> str:
    """Markdown coverage report, mirroring the evaluation report's table style."""

    lines = [
        "# MediFlow evaluation dataset coverage",
        "",
        "| | |",
        "|---|---|",
        f"| Dataset | `{coverage.dataset_name}` |",
        f"| Version | `{coverage.dataset_version}` |",
        f"| Fingerprint | `{coverage.fingerprint}` |",
        f"| Total cases | {coverage.total_cases} |",
    ]
    for section in coverage.sections:
        lines.extend(["", f"## {section.title}", "", "| Item | Count | Note |", "|---|---:|---|"])
        for entry in section.entries:
            value = "n/a" if entry.value is None else str(entry.value)
            lines.append(f"| {entry.name} | {value} | {entry.note} |")
    lines.append("")
    return "\n".join(lines)


__all__ = [
    "CoverageEntry",
    "CoverageSection",
    "DatasetCoverage",
    "build_dataset_coverage",
    "render_coverage_markdown",
    "render_coverage_text",
]
