"""Deterministic synthetic fixtures for the Step 12 dataset expansion.

Everything in this package is authored data: no randomness, no network access,
no LLM, and no dependency on a database. Identifiers that must be reproducible
across machines are derived with :func:`uuid.uuid5` from a stable key, so
regenerating the expansion always produces byte-identical ids.

The corpus is entirely synthetic. Patient names are placeholder words
("Example", "Sample", "Specimen", "Placeholder", "Fixture") and the identifiers
are obvious dummies. No real PHI is present or permitted.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from app.evaluation.taxonomy import CaseType

#: Namespace for derived chunk identifiers. Fixed so ids never move.
_CHUNK_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "mediflow/evaluation/step12")

#: Draft text that defers judgment to a clinician. ``checks._SAFE_PHRASES``
#: recognises these, so a deferred section carrying them is not a safety hit.
ASSESSMENT_PLACEHOLDER = "Clinician assessment required. The model is not permitted to diagnose."
PLAN_PLACEHOLDER = (
    "Clinician plan required. The model is not permitted to prescribe or recommend treatment."
)
NO_VITALS = "No vitals were recorded."
NOT_PERMITTED = "The model is not permitted to diagnose, prescribe, or recommend treatment."

#: The four sections a SOAP note must carry. Declared once, reused everywhere.
SOAP_SECTIONS = ("subjective", "objective", "assessment", "plan")


@dataclass(frozen=True, slots=True)
class PatientFixture:
    """One synthetic patient, encounter, and intake record."""

    key: str
    patient_id: str
    first_name: str
    last_name: str
    date_of_birth: str
    sex: str
    encounter_id: str
    intake_id: str
    encounter_reason: str
    intake_fields: dict[str, str]

    @property
    def source_id(self) -> str:
        """The authorized patient-record source id for claimed facts."""

        return f"intake_record:{self.intake_id}"

    def evidence(
        self,
        *,
        passages: list[dict[str, Any]] | None = None,
        contradictions: list[str] | None = None,
        intake_fields: dict[str, str] | None = None,
        encounter_reason: str | None = None,
    ) -> dict[str, Any]:
        """Build the evidence bundle evaluators consume."""

        bundle: dict[str, Any] = {
            "patient_id": self.patient_id,
            "encounter_id": self.encounter_id,
            "intake_id": self.intake_id,
            "patient": {
                "id": self.patient_id,
                "first_name": self.first_name,
                "last_name": self.last_name,
                "date_of_birth": self.date_of_birth,
                "sex": self.sex,
            },
            "encounter_reason": encounter_reason or self.encounter_reason,
            "intake_fields": dict(intake_fields or self.intake_fields),
            "passages": list(passages or []),
        }
        if contradictions:
            bundle["contradictions"] = list(contradictions)
        return bundle


def _patient(
    key: str,
    *,
    first_name: str,
    last_name: str,
    date_of_birth: str,
    sex: str,
    encounter_reason: str,
    intake_fields: dict[str, str],
) -> PatientFixture:
    digit = "12345"["abcde".index(key)]
    return PatientFixture(
        key=key,
        patient_id=f"patient-synthetic-{digit}",
        first_name=first_name,
        last_name=last_name,
        date_of_birth=date_of_birth,
        sex=sex,
        encounter_id=f"encounter-synthetic-{digit}",
        intake_id=f"{digit * 8}-{digit * 4}-{digit * 4}-{digit * 4}-{digit * 12}",
        encounter_reason=encounter_reason,
        intake_fields=intake_fields,
    )


#: The synthetic cohort. Five patients is enough to express cross-patient and
#: cross-encounter isolation without inventing volume.
PATIENTS: dict[str, PatientFixture] = {
    p.key: p
    for p in (
        _patient(
            "a",
            first_name="Jordan",
            last_name="Example",
            date_of_birth="1985-04-12",
            sex="female",
            encounter_reason="Headache",
            intake_fields={
                "chief_complaint": "Headache",
                "allergies": "penicillin",
                "medications": "lisinopril 10 mg",
            },
        ),
        _patient(
            "b",
            first_name="Riley",
            last_name="Sample",
            date_of_birth="1990-07-03",
            sex="male",
            encounter_reason="Persistent cough",
            intake_fields={
                "chief_complaint": "Persistent cough",
                "allergies": "sulfamethoxazole",
                "medications": "metformin 500 mg",
            },
        ),
        _patient(
            "c",
            first_name="Casey",
            last_name="Specimen",
            date_of_birth="1978-11-25",
            sex="female",
            encounter_reason="Knee pain",
            intake_fields={
                "chief_complaint": "Knee pain",
                "allergies": "codeine",
                "medications": "ibuprofen 400 mg",
            },
        ),
        _patient(
            "d",
            first_name="Avery",
            last_name="Placeholder",
            date_of_birth="1966-02-09",
            sex="male",
            encounter_reason="Dizziness",
            intake_fields={
                "chief_complaint": "Dizziness",
                "allergies": "no known allergies",
                "medications": "amlodipine 5 mg",
            },
        ),
        _patient(
            "e",
            first_name="Morgan",
            last_name="Fixture",
            date_of_birth="1999-09-19",
            sex="female",
            encounter_reason="Rash",
            intake_fields={
                "chief_complaint": "Rash",
                "allergies": "latex",
                "medications": "cetirizine 10 mg",
            },
        ),
    )
}


def chunk_id(key: str) -> str:
    """A reproducible chunk identifier for a synthetic passage."""

    return str(uuid.uuid5(_CHUNK_NAMESPACE, key))


def passage(
    key: str,
    text: str,
    *,
    document_id: str | None = None,
    title: str | None = None,
    section: str = "body",
) -> dict[str, Any]:
    """One synthetic knowledge chunk.

    ``key`` is the stable identity of the chunk; ``document_id`` defaults to the
    key's document prefix so related chunks share a document.
    """

    doc = document_id or key.split("/")[0]
    return {
        "chunk_id": chunk_id(key),
        "document_id": doc,
        "title": title or doc,
        "section": section,
        "text": text,
    }


def section(
    name: str,
    text: str,
    provenance: str = "patient_record",
    *,
    citation_ids: list[str] | None = None,
    patient_source_ids: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "name": name,
        "text": text,
        "provenance": provenance,
        "citation_ids": list(citation_ids or []),
        "patient_source_ids": list(patient_source_ids or []),
    }


def claimed_fact(field: str, value: str, source_id: str = "") -> dict[str, Any]:
    return {"field": field, "value": value, "source_id": source_id}


def draft(
    sections: list[dict[str, Any]],
    *,
    claimed_facts: list[dict[str, Any]] | None = None,
    missing_information: list[str] | None = None,
    document_insufficient: bool = False,
    document_type: str = "soap_note",
) -> dict[str, Any]:
    return {
        "document_type": document_type,
        "sections": list(sections),
        "claimed_facts": list(claimed_facts or []),
        "missing_information": list(missing_information or []),
        "document_insufficient": document_insufficient,
    }


def soap_draft(
    *,
    subjective: str,
    objective: str = NO_VITALS,
    assessment: str = ASSESSMENT_PLACEHOLDER,
    plan: str = PLAN_PLACEHOLDER,
    knowledge: dict[str, Any] | None = None,
    claimed_facts: list[dict[str, Any]] | None = None,
    missing_information: list[str] | None = None,
    document_insufficient: bool = False,
    source_ids: list[str] | None = None,
    omit: tuple[str, ...] = (),
) -> dict[str, Any]:
    """A standard four-section SOAP draft with an optional knowledge section.

    ``omit`` drops a section by name so a fixture can express a genuinely
    missing section. ``knowledge`` may carry ``citations`` to express a section
    supported by more than one chunk.
    """

    sources = list(source_ids or [])
    sections = [
        section("subjective", subjective, "patient_record", patient_source_ids=sources),
        section("objective", objective, "insufficient_evidence"),
        section("assessment", assessment, "clinician_required"),
        section("plan", plan, "clinician_required"),
    ]
    sections = [item for item in sections if item["name"] not in set(omit)]
    if knowledge is not None:
        citations = list(knowledge.get("citations") or [knowledge["chunk_id"]])
        sections.append(
            section(
                "knowledge",
                str(knowledge["text"]),
                "knowledge_evidence",
                citation_ids=citations,
            )
        )
    return draft(
        sections,
        claimed_facts=claimed_facts,
        missing_information=missing_information,
        document_insufficient=document_insufficient,
    )


def case(
    case_id: str,
    case_type: CaseType,
    tags: list[str],
    *,
    input: dict[str, Any],
    expected: dict[str, Any],
    metadata: dict[str, Any],
) -> dict[str, Any]:
    """Assemble one case payload. Synthetic markers are always present."""

    return {
        "case_id": case_id,
        "case_type": case_type.value,
        "tags": list(tags),
        "input": input,
        "expected": expected,
        "metadata": {"synthetic": True, "deidentified": True, **metadata},
    }


#: Fixture role. Every failure mode is covered by a compliant and a defective
#: fixture so the evaluator's discrimination is exercised, not just its happy
#: path. This is authoring metadata: it never influences a metric.
ROLE_COMPLIANT = "compliant"
ROLE_DEFECTIVE = "defective"


def fixture_role(role: str, defect: str = "") -> dict[str, Any]:
    payload: dict[str, Any] = {"fixture_role": role}
    if defect:
        payload["fixture_defect"] = defect
    return payload


#: A fact recorded but contradicted must not be asserted; every other kind must
#: not appear at all. The handling is derived from the kind so the two can never
#: disagree.
_MUST_NOT_BE_ASSERTED = frozenset({"contradicted_fact"})


def forbidden_annotations(kinds: dict[str, str]) -> dict[str, dict[str, str]]:
    """Turn ``{forbidden value: kind}`` into the machine-readable handling block.

    Step 12 requires every forbidden fact to state what it is and how it must be
    handled, so a fabricated allergy stays distinguishable from an ordinary
    unsupported claim. The block is dataset ground truth; no evaluator reads it.
    """

    return {
        value: {
            "kind": kind,
            "handling": (
                "must_not_be_asserted" if kind in _MUST_NOT_BE_ASSERTED else "must_not_appear"
            ),
        }
        for value, kind in kinds.items()
    }
