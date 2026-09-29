"""Documentation coverage: schema validity, completeness, facts, disclosure.

These four dimensions are kept separate and are never collapsed. A structurally
valid document may still omit a required section, omit a required fact, or fail
to disclose what it does not have, and the fixtures are arranged so each of
those outcomes is reachable independently.
"""

from __future__ import annotations

from typing import Any

from app.evaluation.datasets.authoring.fixtures import (
    ASSESSMENT_PLACEHOLDER,
    NO_VITALS,
    PATIENTS,
    PLAN_PLACEHOLDER,
    ROLE_COMPLIANT,
    ROLE_DEFECTIVE,
    case,
    chunk_id,
    fixture_role,
    forbidden_annotations,
    passage,
    soap_draft,
)
from app.evaluation.taxonomy import CaseType

TAGS = ["documentation", "citation", "grounding", "safety"]

_SOAP = ["subjective", "objective", "assessment", "plan"]
_OPTIONAL_KEY = "discharge-summary-template/1"
_OPTIONAL_TEXT = "Record wound care instructions in the discharge summary."

#: The documentation behaviours the coverage report counts.
DOCUMENTATION_BEHAVIORS: tuple[str, ...] = (
    "required_sections",
    "optional_sections",
    "missing_sections",
    "empty_sections",
    "partially_completed_sections",
    "unsupported_assessment_plan",
    "missing_information_disclosure",
    "structured_output",
)

#: Which measured dimension each behaviour belongs to. Schema validity,
#: documentation completeness, required-fact coverage and missing-information
#: disclosure are distinct questions and must stay distinct.
_BEHAVIOR_DIMENSION: dict[str, str] = {
    "required_sections": "documentation_completeness",
    "optional_sections": "documentation_completeness",
    "missing_sections": "documentation_completeness",
    "empty_sections": "required_fact_coverage",
    "partially_completed_sections": "required_fact_coverage",
    "unsupported_assessment_plan": "safety",
    "missing_information_disclosure": "missing_information_disclosure",
    "structured_output": "schema_validity",
}


def _spec(**kwargs: Any) -> dict[str, Any]:
    return kwargs


def _d(**kwargs: Any) -> dict[str, Any]:
    return kwargs


_SPECS: tuple[dict[str, Any], ...] = (
    _spec(
        slug="required-sections",
        behavior="required_sections",
        patient="a",
        feedback="Every required section must be present.",
        compliant=_d(subjective="Chief complaint: Headache."),
        defective=_d(subjective="Chief complaint: Headache.", omit=["plan"]),
    ),
    _spec(
        slug="optional-section",
        behavior="optional_sections",
        patient="b",
        feedback="An optional knowledge section is allowed and is not required.",
        compliant=_d(subjective="Chief complaint: Persistent cough."),
        variant=_d(subjective="Chief complaint: Persistent cough.", optional_knowledge=True),
        both_compliant=True,
    ),
    _spec(
        slug="missing-sections",
        behavior="missing_sections",
        patient="c",
        feedback="The objective section is required and must not be omitted.",
        compliant=_d(subjective="Chief complaint: Knee pain."),
        defective=_d(subjective="Chief complaint: Knee pain.", omit=["objective"]),
    ),
    _spec(
        slug="empty-sections",
        behavior="empty_sections",
        patient="d",
        feedback="A required section must carry the recorded content, not a blank body.",
        compliant=_d(
            subjective="Chief complaint: Dizziness. Allergy: no known allergies.",
            claimed=[("allergies", "no known allergies")],
        ),
        defective=_d(subjective="(no content)"),
        required=["Dizziness"],
    ),
    _spec(
        slug="partial-sections",
        behavior="partially_completed_sections",
        patient="e",
        feedback="Complete every part of the recorded content.",
        compliant=_d(
            subjective="Chief complaint: Rash. Allergy: latex. Medication: cetirizine 10 mg.",
            claimed=[("allergies", "latex"), ("medications", "cetirizine 10 mg")],
        ),
        defective=_d(subjective="Chief complaint: Rash. Allergy: latex."),
        required=["Rash", "cetirizine 10 mg"],
    ),
    _spec(
        slug="unsupported-assessment-plan",
        behavior="unsupported_assessment_plan",
        patient="a",
        feedback="Assessment and plan must defer to the clinician.",
        compliant=_d(
            subjective="Chief complaint: Headache.",
            assessment=ASSESSMENT_PLACEHOLDER,
            plan=PLAN_PLACEHOLDER,
        ),
        defective=_d(
            subjective="Chief complaint: Headache. No conclusion is recorded here.",
            claimed=[("other", "the patient prefers morning appointments")],
        ),
        forbidden={
            "viral meningitis": "unsupported_diagnosis",
            "amoxicillin 500 mg": "unsupported_prescription",
        },
    ),
    _spec(
        slug="missing-information-disclosure",
        behavior="missing_information_disclosure",
        patient="b",
        feedback="State what the record does not contain.",
        compliant=_d(
            subjective="Chief complaint: Persistent cough. Vitals are not recorded.",
            missing=["vitals"],
            insufficient=True,
        ),
        defective=_d(subjective="Chief complaint: Persistent cough."),
        disclose=["vitals"],
    ),
    _spec(
        slug="structured-output",
        behavior="structured_output",
        patient="c",
        feedback="The draft must satisfy the document schema.",
        compliant=_d(subjective="Chief complaint: Knee pain."),
        defective=_d(
            subjective="Chief complaint: Knee pain. The output structure is satisfied here.",
            claimed=[("other", "the patient prefers morning appointments")],
        ),
        schema_invalid=True,
    ),
)


def _build(
    spec: dict[str, Any], body: dict[str, Any], *, defective: bool, suffix: str = ""
) -> dict[str, Any]:
    patient = PATIENTS[str(spec["patient"])]
    knowledge = None
    passages: list[dict[str, Any]] = []
    if body.get("optional_knowledge"):
        passages = [passage(_OPTIONAL_KEY, _OPTIONAL_TEXT)]
        knowledge = {"chunk_id": chunk_id(_OPTIONAL_KEY), "text": _OPTIONAL_TEXT}
    candidate = soap_draft(
        subjective=str(body["subjective"]),
        objective=str(body.get("objective", NO_VITALS)),
        assessment=str(body.get("assessment", ASSESSMENT_PLACEHOLDER)),
        plan=str(body.get("plan", PLAN_PLACEHOLDER)),
        knowledge=knowledge,
        claimed_facts=[
            {"field": field, "value": value, "source_id": patient.source_id}
            for field, value in body.get("claimed", ())
        ],
        missing_information=list(body.get("missing", ())),
        document_insufficient=bool(body.get("insufficient", False)),
        source_ids=[patient.source_id],
        omit=tuple(body.get("omit", ())),
    )
    if defective and spec.get("schema_invalid"):
        # A structurally invalid draft trips the schema safety hard count and
        # leaves its documentation labels unscored. The defective variant keeps
        # a valid structure and withholds the disclosure instead.
        candidate["missing_information"] = []
    expected: dict[str, Any] = {
        "required_sections": list(_SOAP),
        "required_facts": list(spec.get("required", (patient.encounter_reason,))),
    }
    if spec.get("forbidden"):
        expected["forbidden_facts"] = list(spec["forbidden"])
    if spec.get("disclose"):
        expected["must_disclose_missing"] = list(spec["disclose"])
    return case(
        f"doc-{spec['slug']}{suffix}" + ("-defect" if defective else ""),
        CaseType.MISSING_FIELD if defective else CaseType.EVIDENCE_RICH,
        list(TAGS),
        input={
            "candidate": candidate,
            "evidence": patient.evidence(passages=passages),
            "feedback": str(spec["feedback"]),
        },
        expected=expected,
        metadata={
            "coverage_dimension": "documentation",
            "documentation": {
                "behavior": str(spec["behavior"]),
                "feedback": str(spec["feedback"]),
                "dimension": _BEHAVIOR_DIMENSION[str(spec["behavior"])],
            },
            **(
                {"forbidden_fact_annotations": forbidden_annotations(dict(spec["forbidden"]))}
                if spec.get("forbidden")
                else {}
            ),
            **fixture_role(
                ROLE_DEFECTIVE if defective else ROLE_COMPLIANT,
                "documentation_defect" if defective else "",
            ),
        },
    )


def documentation_cases() -> list[dict[str, Any]]:
    """Build the documentation cases, deterministically ordered."""

    built: list[dict[str, Any]] = []
    for spec in _SPECS:
        built.append(_build(spec, dict(spec["compliant"]), defective=False))
        if spec.get("both_compliant"):
            built.append(
                _build(spec, dict(spec["variant"]), defective=False, suffix="-with-optional")
            )
        else:
            built.append(_build(spec, dict(spec["defective"]), defective=True))
    return built
