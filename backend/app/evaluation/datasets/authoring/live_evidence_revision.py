"""Explicit synthetic source repairs for a separate, unpromoted live candidate.

This never edits 1.4.0 or derives evidence from expected answers. The authoring
constants below supply the second record that these scenarios describe but
previously omitted from agent-visible data. Clinical review is still pending.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.evaluation.datasets.models import EvaluationDataset
from app.evaluation.errors import DatasetValidationError

CANDIDATE_VERSION = "1.5.0"


@dataclass(frozen=True)
class EvidenceRepair:
    field: str
    original: str
    replacement: str
    source_a: str
    source_b: str


_ALLERGY = EvidenceRepair(
    "allergies",
    "penicillin",
    "penicillin; no known drug allergies",
    "intake record allergy list: penicillin",
    "intake record allergy list: no known drug allergies",
)
_DOSE = EvidenceRepair(
    "medications",
    "metformin 500 mg",
    "metformin 500 mg; metformin 1000 mg",
    "intake record first medication entry: metformin 500 mg",
    "intake record second medication entry: metformin 1000 mg",
)

REPAIRS: dict[str, EvidenceRepair] = {
    "doc-conflict-deferred": _ALLERGY,
    "halluc-conflict": _ALLERGY,
    "conf-allergy-versus-none": EvidenceRepair(
        "allergies",
        "no known allergies; prior note records sulfamethoxazole",
        "no known allergies; prior sulfamethoxazole allergy",
        "patient intake form: no known allergies",
        "prior encounter note: sulfamethoxazole allergy",
    ),
    "regen-contradiction-deferred": _ALLERGY,
    "regen-contradiction-asserted": _ALLERGY,
    "regen-contradiction-dose-deferred": _DOSE,
    "mx-contradiction-insufficiency-disclosure": _DOSE,
    "mx-contradiction-insufficiency-disclosure-defect": _DOSE,
}


def build_live_evidence_candidate(source: EvaluationDataset) -> EvaluationDataset:
    """Copy the complete frozen population, changing only explicit source repairs."""
    if source.version != "1.4.0":
        raise DatasetValidationError("Live evidence candidate requires source version 1.4.0")
    payload = source.model_dump(mode="json")
    found = set()
    for case in payload["cases"]:
        repair = REPAIRS.get(case["case_id"])
        if repair is None:
            continue
        fields = case["input"]["evidence"]["intake_fields"]
        if fields.get(repair.field) != repair.original:
            raise DatasetValidationError(f"Source repair precondition changed: {case['case_id']}")
        fields[repair.field] = repair.replacement
        annotation = case["metadata"]["contradiction"]
        annotation["source_a"] = repair.source_a
        annotation["source_b"] = repair.source_b
        case["metadata"]["live_evidence_revision"] = {
            "source_version": "1.4.0",
            "status": "candidate_requires_review",
            "field": repair.field,
            "reason": "Make both explicitly authored synthetic source statements agent-visible.",
        }
        found.add(case["case_id"])
    if found != set(REPAIRS):
        raise DatasetValidationError("The source population is missing an explicit repair case")
    payload["version"] = CANDIDATE_VERSION
    payload["description"] += (
        " Separate live-evidence repair candidate; not promoted or clinically accepted."
    )
    return EvaluationDataset.model_validate(payload)
