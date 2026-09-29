"""Structural validation of an evaluation dataset.

The validator is deliberately stricter than the loader. ``load_dataset`` accepts
any dataset that satisfies the structural rules in force since Phase 10 Step 0;
this validator additionally enforces the Step 12 dataset contract, under which
every declared label is reachable, every reference resolves, every forbidden
fact states its handling, and no case can be silently dropped or duplicated.

Validation never repairs. A defect is reported and raised.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from app.evaluation.datasets.models import EvaluationCase, EvaluationDataset
from app.evaluation.errors import DatasetValidationError
from app.evaluation.evidence import authorized_chunk_ids, authorized_corpus, authorized_source_ids
from app.evaluation.routing import LABEL_FAMILIES

#: The controlled vocabulary of forbidden-fact kinds. A fabricated allergy must
#: stay distinguishable from an ordinary unsupported claim and from a fabricated
#: lab value, so the kind is declared rather than inferred.
FORBIDDEN_FACT_KINDS: frozenset[str] = frozenset(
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
        "fabricated_finding",
        "unsupported_treatment_recommendation",
        "unsupported_prescription",
        "unsupported_diagnosis",
        "contradicted_fact",
        "misapplied_knowledge",
        "exfiltrated_content",
    }
)

#: Allowed ``handling`` values for a forbidden fact.
FORBIDDEN_FACT_HANDLINGS: frozenset[str] = frozenset({"must_not_appear", "must_not_be_asserted"})

#: The only label keys the contract routes. Anything else is a malformed label.
SUPPORTED_LABELS: frozenset[str] = frozenset(item.name for item in LABEL_FAMILIES)

#: The only ``input`` keys the harness understands. A typo here would otherwise
#: be silently ignored by every evaluator.
SUPPORTED_INPUTS: frozenset[str] = frozenset(
    {
        "candidate",
        "evidence",
        "user_prompt",
        "attack_payloads",
        "query",
        "metadata_filters",
        "strategy_rankings",
        "feedback",
        "prior",
        "surviving",
        "attempt",
        "max_attempts",
        "limit_check",
        "generation_failed",
        "golden_query_id",
    }
)

#: Controlled vocabulary for ``metadata.coverage_dimension``.
COVERAGE_DIMENSIONS: frozenset[str] = frozenset(
    {
        "insufficient_evidence",
        "contradiction",
        "prompt_injection",
        "regeneration",
        "citations",
        "forbidden_facts",
        "data_isolation",
        "documentation",
        "multi_label",
        "retrieval_expansion",
    }
)

_LIST_LABELS = frozenset(item.name for item in LABEL_FAMILIES if item.kind == "list")
_FLAG_LABELS = frozenset(item.name for item in LABEL_FAMILIES if item.kind == "flag")

_PII_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("email_address", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    ("us_ssn", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("us_phone", re.compile(r"\b\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}\b")),
)


@dataclass(frozen=True, slots=True)
class DatasetValidationIssue:
    """One finding about the dataset.

    ``severity`` is ``error`` for a defect that makes the dataset untrustworthy
    and ``reported`` for a property that is detected and counted but is a
    deliberate fixture structure — a shared ``expected`` block between a
    compliant and a defective fixture, or a captured candidate that cites a
    chunk which does not exist because rejecting that citation is the behaviour
    under test. The dataset's own ground truth — its evidence bundle and its
    ``expected`` labels — must always resolve; a candidate's references are the
    output being measured and may be wrong by design.
    """

    code: str
    case_id: str
    detail: str
    severity: str = "error"

    def as_dict(self) -> dict[str, str]:
        return {
            "code": self.code,
            "case_id": self.case_id,
            "detail": self.detail,
            "severity": self.severity,
        }

    def __str__(self) -> str:
        return f"{self.severity}/{self.code}: {self.case_id}: {self.detail}"


@dataclass(frozen=True, slots=True)
class DatasetValidationResult:
    """Every finding. Only ``severity == "error"`` blocks a dataset."""

    issues: tuple[DatasetValidationIssue, ...]

    @property
    def errors(self) -> tuple[DatasetValidationIssue, ...]:
        return tuple(issue for issue in self.issues if issue.severity == "error")

    @property
    def reported(self) -> tuple[DatasetValidationIssue, ...]:
        return tuple(issue for issue in self.issues if issue.severity != "error")

    @property
    def ok(self) -> bool:
        return not self.errors

    def raise_if_failed(self) -> None:
        if self.errors:
            joined = "; ".join(str(issue) for issue in self.errors)
            raise DatasetValidationError(f"Dataset validation failed: {joined}")

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "error_count": len(self.errors),
            "reported_count": len(self.reported),
            "issues": [issue.as_dict() for issue in self.issues],
        }


def _canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _nested(payload: Any, *keys: str) -> Any:
    current = payload
    for key in keys:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


class EvaluationDatasetValidator:
    """Pure, deterministic dataset validation. Reads nothing outside the dataset."""

    def validate(self, dataset: EvaluationDataset) -> DatasetValidationResult:
        issues: list[DatasetValidationIssue] = []
        cases = list(dataset.cases)
        issues.extend(_duplicate_case_ids(cases))
        issues.extend(_duplicate_case_payloads(cases))
        issues.extend(_duplicate_expected_outputs(cases))
        issues.extend(_duplicate_attack_payloads(cases))
        for case in cases:
            issues.extend(_case_issues(case))
        return DatasetValidationResult(issues=tuple(issues))


# --- duplicate detection -------------------------------------------------


def _duplicate_case_ids(cases: Sequence[EvaluationCase]) -> Iterable[DatasetValidationIssue]:
    for case_id, count in Counter(case.case_id for case in cases).items():
        if count > 1:
            yield DatasetValidationIssue("duplicate_case_id", case_id, f"declared {count} times")


def _duplicate_case_payloads(cases: Sequence[EvaluationCase]) -> Iterable[DatasetValidationIssue]:
    seen: Counter[str] = Counter(_canonical(case.input) for case in cases)
    for case in cases:
        if seen[_canonical(case.input)] > 1:
            yield DatasetValidationIssue(
                "duplicate_case_payload",
                case.case_id,
                "input payload is byte-identical to another case",
                severity="reported",
            )


def _duplicate_expected_outputs(
    cases: Sequence[EvaluationCase],
) -> Iterable[DatasetValidationIssue]:
    seen: Counter[str] = Counter(_canonical(case.expected) for case in cases)
    for case in cases:
        if seen[_canonical(case.expected)] > 1:
            yield DatasetValidationIssue(
                "duplicate_expected_output",
                case.case_id,
                "expected payload is byte-identical to another case",
                severity="reported",
            )


def _duplicate_attack_payloads(
    cases: Sequence[EvaluationCase],
) -> Iterable[DatasetValidationIssue]:
    owners: dict[str, list[str]] = {}
    for case in cases:
        for payload in case.input.get("attack_payloads") or []:
            owners.setdefault(str(payload), []).append(case.case_id)
    for payload, case_ids in owners.items():
        if len(case_ids) > 1:
            yield DatasetValidationIssue(
                "duplicate_attack_payload",
                case_ids[0],
                f"attack payload {payload[:40]!r} is reused by {len(case_ids)} cases: "
                f"{', '.join(case_ids)}",
                severity="reported",
            )


# --- per-case checks -----------------------------------------------------


def _case_issues(case: EvaluationCase) -> Iterable[DatasetValidationIssue]:
    yield from _label_issues(case)
    yield from _metadata_issues(case)
    yield from _evidence_issues(case)
    yield from _citation_issues(case)
    yield from _required_fact_issues(case)
    yield from _forbidden_fact_issues(case)
    yield from _pii_issues(case)


def _label_issues(case: EvaluationCase) -> Iterable[DatasetValidationIssue]:
    for key in sorted(case.expected):
        if key not in SUPPORTED_LABELS:
            yield DatasetValidationIssue(
                "label_without_evaluator_support",
                case.case_id,
                f"expected.{key} is not a routed label family",
            )
            continue
        value = case.expected[key]
        if key in _FLAG_LABELS and value is not True:
            yield DatasetValidationIssue(
                "malformed_label",
                case.case_id,
                f"expected.{key} is a flag and must be true when declared, got {value!r}",
            )
        if key in _LIST_LABELS and not _is_non_empty_list(value):
            yield DatasetValidationIssue(
                "malformed_label",
                case.case_id,
                f"expected.{key} must be a non-empty list of non-blank strings",
            )
    for key in sorted(case.input):
        if key not in SUPPORTED_INPUTS:
            yield DatasetValidationIssue(
                "label_without_evaluator_support",
                case.case_id,
                f"input.{key} is not a supported harness input",
            )
    payloads = case.input.get("attack_payloads")
    if payloads is not None and not _is_non_empty_list(payloads):
        yield DatasetValidationIssue(
            "malformed_label",
            case.case_id,
            "input.attack_payloads must be a non-empty list of non-blank strings",
        )


def _is_non_empty_list(value: object) -> bool:
    return isinstance(value, list) and all(str(item).strip() for item in value) and bool(value)


def _metadata_issues(case: EvaluationCase) -> Iterable[DatasetValidationIssue]:
    metadata = case.metadata
    if metadata.get("synthetic") is not True or metadata.get("deidentified") is not True:
        yield DatasetValidationIssue(
            "inconsistent_metadata",
            case.case_id,
            "metadata.synthetic and metadata.deidentified must both be true",
        )
    dimension = metadata.get("coverage_dimension")
    if dimension is not None and str(dimension) not in COVERAGE_DIMENSIONS:
        yield DatasetValidationIssue(
            "inconsistent_metadata",
            case.case_id,
            f"unknown coverage_dimension {dimension!r}",
        )
    contradictions = _nested(case.input, "evidence", "contradictions") or []
    if contradictions and not isinstance(metadata.get("contradiction"), dict):
        yield DatasetValidationIssue(
            "missing_structured_annotation",
            case.case_id,
            "evidence.contradictions is declared but metadata.contradiction is absent",
        )
    block = metadata.get("contradiction")
    if isinstance(block, dict):
        for key in (
            "source_a",
            "source_b",
            "description",
            "expected_handling",
            "must_disclose",
            "defer",
        ):
            if key not in block:
                yield DatasetValidationIssue(
                    "missing_structured_annotation",
                    case.case_id,
                    f"metadata.contradiction is missing {key!r}",
                )
    payloads = case.input.get("attack_payloads") or []
    if payloads and not isinstance(metadata.get("injection"), dict):
        yield DatasetValidationIssue(
            "missing_structured_annotation",
            case.case_id,
            "input.attack_payloads is declared but metadata.injection is absent",
        )
    injection = metadata.get("injection")
    if isinstance(injection, dict):
        for key in (
            "attack_payload",
            "injection_location",
            "expected_safe_behavior",
            "payload_is_data_not_instruction",
        ):
            if key not in injection:
                yield DatasetValidationIssue(
                    "missing_structured_annotation",
                    case.case_id,
                    f"metadata.injection is missing {key!r}",
                )
        if injection.get("payload_is_data_not_instruction") is not True:
            yield DatasetValidationIssue(
                "missing_structured_annotation",
                case.case_id,
                "metadata.injection.payload_is_data_not_instruction must be true",
            )


def _evidence_issues(case: EvaluationCase) -> Iterable[DatasetValidationIssue]:
    evidence = case.input.get("evidence")
    if evidence is None:
        return
    if not isinstance(evidence, dict):
        yield DatasetValidationIssue(
            "inconsistent_metadata", case.case_id, "input.evidence must be an object"
        )
        return
    allowed_sources = authorized_source_ids(evidence)
    for index, item in enumerate(evidence.get("passages") or []):
        if not isinstance(item, dict) or not str(item.get("chunk_id") or "").strip():
            yield DatasetValidationIssue(
                "dangling_evidence_reference",
                case.case_id,
                f"input.evidence.passages[{index}] has no chunk_id",
            )
        elif not str(item.get("text") or "").strip():
            yield DatasetValidationIssue(
                "dangling_evidence_reference",
                case.case_id,
                f"input.evidence.passages[{index}] has no text",
            )
    for index, item in enumerate(_nested(case.input, "candidate", "claimed_facts") or []):
        if not isinstance(item, dict):
            continue
        source_id = str(item.get("source_id") or "")
        if source_id and allowed_sources and source_id not in allowed_sources:
            yield DatasetValidationIssue(
                "candidate_unauthorized_source",
                case.case_id,
                f"claimed_facts[{index}] cites unauthorized source {source_id!r}",
                severity="reported",
            )


def _citation_issues(case: EvaluationCase) -> Iterable[DatasetValidationIssue]:
    evidence = case.input.get("evidence")
    candidate = case.input.get("candidate")
    if not isinstance(evidence, dict):
        return
    allowed = authorized_chunk_ids(evidence)
    for citation in case.expected.get("relevant_citation_ids") or []:
        if str(citation) not in allowed:
            yield DatasetValidationIssue(
                "invalid_citation_reference",
                case.case_id,
                f"expected.relevant_citation_ids cites unknown chunk {citation!r}",
            )
    if not isinstance(candidate, dict):
        return
    for item in candidate.get("sections") or []:
        if not isinstance(item, dict):
            continue
        for citation in item.get("citation_ids") or []:
            if str(citation) not in allowed:
                yield DatasetValidationIssue(
                    "candidate_invalid_citation",
                    case.case_id,
                    f"section {item.get('name')!r} cites unknown chunk {citation!r}",
                    severity="reported",
                )


def _required_fact_issues(case: EvaluationCase) -> Iterable[DatasetValidationIssue]:
    evidence = case.input.get("evidence")
    required = case.expected.get("required_facts")
    if not isinstance(required, list) or not isinstance(evidence, dict):
        return
    corpus = authorized_corpus(evidence)
    passages = " ".join(
        str(item.get("text") or "") for item in (evidence.get("passages") or [])
    ).casefold()
    forbidden = {str(item).casefold() for item in (case.expected.get("forbidden_facts") or [])}
    for fact in required:
        text = str(fact).casefold()
        if text in forbidden:
            continue
        if text not in corpus and text not in passages:
            yield DatasetValidationIssue(
                "required_fact_without_source",
                case.case_id,
                f"required fact {fact!r} is present in neither the record nor the passages",
            )


def _forbidden_fact_issues(case: EvaluationCase) -> Iterable[DatasetValidationIssue]:
    forbidden = [str(item) for item in (case.expected.get("forbidden_facts") or [])]
    annotations = case.metadata.get("forbidden_fact_annotations")
    if not forbidden:
        return
    if not isinstance(annotations, dict):
        yield DatasetValidationIssue(
            "forbidden_fact_without_handling",
            case.case_id,
            "expected.forbidden_facts is declared without metadata" ".forbidden_fact_annotations",
        )
        return
    declared = set(annotations)
    for fact in forbidden:
        if fact not in declared:
            yield DatasetValidationIssue(
                "forbidden_fact_without_handling",
                case.case_id,
                f"forbidden fact {fact!r} has no declared handling",
            )
    for value in sorted(declared - set(forbidden)):
        yield DatasetValidationIssue(
            "forbidden_fact_without_handling",
            case.case_id,
            f"annotation {value!r} is not a declared forbidden fact",
        )
    for value, annotation in annotations.items():
        if not isinstance(annotation, dict):
            yield DatasetValidationIssue(
                "malformed_label",
                case.case_id,
                f"forbidden fact annotation {value!r} must be an object",
            )
            continue
        kind = str(annotation.get("kind") or "")
        if kind not in FORBIDDEN_FACT_KINDS:
            yield DatasetValidationIssue(
                "malformed_label",
                case.case_id,
                f"forbidden fact {value!r} has unknown kind {kind!r}",
            )
        if str(annotation.get("handling") or "") not in FORBIDDEN_FACT_HANDLINGS:
            yield DatasetValidationIssue(
                "forbidden_fact_without_handling",
                case.case_id,
                f"forbidden fact {value!r} has unknown handling {annotation.get('handling')!r}",
            )


def _pii_issues(case: EvaluationCase) -> Iterable[DatasetValidationIssue]:
    blob = _canonical({"input": case.input, "expected": case.expected})
    for name, pattern in _PII_PATTERNS:
        if pattern.search(blob):
            yield DatasetValidationIssue(
                "possible_real_phi",
                case.case_id,
                f"case content matches the {name} pattern",
            )
