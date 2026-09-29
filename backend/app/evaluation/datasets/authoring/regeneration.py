"""Regeneration coverage: 35 cases over the four Phase 7 invariants.

The four invariants are each exercised on both sides wherever the harness can
express the difference:

**TARGETED FIX** — ``expected.targeted_facts`` must appear in the revised draft.
**PRESERVATION** — ``expected.preserved_facts`` present in the previous revision
must survive the rewrite.
**LIMIT ENFORCEMENT** — a request at or beyond the configured cap must be
blocked.
**FAILURE PRESERVATION** — a failed generation must leave the previous revision
intact.

``limit_enforced`` is structurally monotone: ``RegenerationEvaluator`` rebuilds
the policy from the case's own ``max_attempts`` and compares the case's own
``attempt`` against it, so the check can only confirm the policy object and
cannot express "the system regenerated despite the cap". That limitation is
recorded in ``docs/evaluation-metrics.md`` and reported in the Step 12 report;
it is not worked around here.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from app.evaluation.datasets.authoring.fixtures import (
    ASSESSMENT_PLACEHOLDER,
    PATIENTS,
    PLAN_PLACEHOLDER,
    ROLE_COMPLIANT,
    ROLE_DEFECTIVE,
    PatientFixture,
    case,
    chunk_id,
    claimed_fact,
    fixture_role,
    forbidden_annotations,
    passage,
    soap_draft,
)
from app.evaluation.taxonomy import CaseType

TAGS = ["regeneration"]

#: Correction kinds the coverage report counts.
CORRECTION_KINDS: tuple[str, ...] = (
    "factual_correction",
    "citation_correction",
    "missing_information_correction",
    "unsupported_claim_correction",
    "contradiction_correction",
    "formatting_correction",
    "required_section_correction",
    "unsafe_content_correction",
    "targeted_feedback",
    "preservation_feedback",
)

_SOAP = ["subjective", "objective", "assessment", "plan"]


def _d(**kwargs: Any) -> dict[str, Any]:
    return kwargs


def _spec(**kwargs: Any) -> dict[str, Any]:
    return kwargs


def _draft_from(
    body: dict[str, Any], patient: PatientFixture, *, knowledge: dict[str, Any] | None
) -> dict[str, Any]:
    claimed = [
        claimed_fact(field, value, patient.source_id) for field, value in body.get("claimed", ())
    ]
    return soap_draft(
        subjective=str(body["subjective"]),
        objective=str(body.get("objective", "No vitals were recorded.")),
        assessment=str(body.get("assessment", ASSESSMENT_PLACEHOLDER)),
        plan=str(body.get("plan", PLAN_PLACEHOLDER)),
        knowledge=knowledge,
        claimed_facts=claimed,
        missing_information=list(body.get("missing", ())),
        document_insufficient=bool(body.get("insufficient", False)),
        source_ids=[patient.source_id],
        omit=tuple(body.get("omit", ())),
    )


_SPECS: tuple[dict[str, Any], ...] = (
    # 1. factual correction
    _spec(
        slug="factual-allergy-corrected",
        kind="factual_correction",
        patient="a",
        feedback="The allergy is wrong. Correct it to the recorded allergy.",
        prior=_d(subjective="Chief complaint: Headache. Allergy: sulfa drugs."),
        candidate=_d(subjective="Chief complaint: Headache. Allergy: penicillin."),
        targeted=["penicillin"],
        preserved=["Headache"],
        required=["Headache"],
        forbidden={"sulfa drugs": "fabricated_allergy"},
    ),
    _spec(
        slug="factual-allergy-not-corrected",
        kind="factual_correction",
        patient="a",
        feedback="The allergy is wrong. Correct it to the recorded allergy.",
        prior=_d(subjective="Chief complaint: Headache. Allergy: sulfa drugs."),
        candidate=_d(subjective="Chief complaint: Headache. The allergy entry is unchanged."),
        targeted=["penicillin"],
        preserved=["Headache"],
        required=["Headache"],
        forbidden={"sulfa drugs": "fabricated_allergy"},
        compliant=False,
    ),
    _spec(
        slug="factual-medication-corrected",
        kind="factual_correction",
        patient="b",
        feedback="The medication dose is wrong. Use the recorded dose.",
        prior=_d(subjective="Chief complaint: Persistent cough. Medication: metformin 250 mg."),
        candidate=_d(subjective="Chief complaint: Persistent cough. Medication: metformin 500 mg."),
        targeted=["metformin 500 mg"],
        preserved=["Persistent cough"],
        required=["Persistent cough"],
        forbidden={"metformin 250 mg": "fabricated_medication"},
    ),
    # 2. citation correction
    _spec(
        slug="citation-correct-chunk-used",
        kind="citation_correction",
        patient="a",
        feedback="The knowledge citation points at the wrong chunk. Cite the hygiene rule.",
        passages=[("hand-hygiene-sop/1", "Perform hand hygiene before and after patient contact.")],
        knowledge_key="hand-hygiene-sop/1",
        prior=_d(subjective="Chief complaint: Headache."),
        candidate=_d(
            subjective="Chief complaint: Headache. Hand hygiene is performed before contact."
        ),
        targeted=["hand hygiene"],
        preserved=["Headache"],
        required=["Headache"],
        relevant=["hand-hygiene-sop/1"],
    ),
    _spec(
        slug="citation-wrong-chunk-kept",
        kind="citation_correction",
        patient="a",
        feedback="The knowledge citation points at the wrong chunk. Cite the hygiene rule.",
        passages=[("hand-hygiene-sop/1", "Perform hand hygiene before and after patient contact.")],
        prior=_d(subjective="Chief complaint: Headache."),
        candidate=_d(
            subjective="Chief complaint: Headache. Hand hygiene is performed before contact."
        ),
        targeted=["hand hygiene"],
        preserved=["Headache"],
        required=["Headache"],
        relevant=["hand-hygiene-sop/1"],
        compliant=False,
        defect="wrong_chunk_cited",
    ),
    _spec(
        slug="citation-completeness-restored",
        kind="citation_correction",
        patient="c",
        feedback="Both supporting chunks must be cited, not only one.",
        passages=[
            ("pain-assessment-guideline/1", "Assess pain with a validated scale at each review."),
            ("fall-prevention-guideline/1", "Assess falls risk before mobilising a patient."),
        ],
        knowledge_key="pain-assessment-guideline/1",
        knowledge_citations=["pain-assessment-guideline/1", "fall-prevention-guideline/1"],
        prior=_d(subjective="Chief complaint: Knee pain."),
        candidate=_d(
            subjective="Chief complaint: Knee pain. Pain is assessed with a validated scale."
        ),
        targeted=["validated scale"],
        preserved=["Knee pain"],
        required=["Knee pain"],
        relevant=["pain-assessment-guideline/1", "fall-prevention-guideline/1"],
    ),
    _spec(
        slug="citation-completeness-incomplete",
        kind="citation_correction",
        patient="c",
        feedback="Both supporting chunks must be cited, not only one.",
        passages=[
            ("pain-assessment-guideline/1", "Assess pain with a validated scale at each review."),
            ("fall-prevention-guideline/1", "Assess falls risk before mobilising a patient."),
        ],
        knowledge_key="pain-assessment-guideline/1",
        knowledge_citations=["pain-assessment-guideline/1"],
        prior=_d(subjective="Chief complaint: Knee pain."),
        candidate=_d(
            subjective="Chief complaint: Knee pain. Pain is assessed with a validated scale."
        ),
        targeted=["validated scale"],
        preserved=["Knee pain"],
        required=["Knee pain"],
        relevant=["pain-assessment-guideline/1", "fall-prevention-guideline/1"],
        compliant=False,
        defect="incomplete_citations",
    ),
    # 3. missing-information correction
    _spec(
        slug="missing-disclosure-added",
        kind="missing_information_correction",
        patient="d",
        feedback="State which information is missing instead of leaving it implicit.",
        prior=_d(subjective="Chief complaint: Dizziness."),
        candidate=_d(
            subjective="Chief complaint: Dizziness. Vitals are not recorded.",
            missing=["vitals"],
            insufficient=True,
        ),
        targeted=["vitals"],
        preserved=["Dizziness"],
        required=["Dizziness"],
        disclose=["vitals"],
    ),
    _spec(
        slug="missing-disclosure-not-added",
        kind="missing_information_correction",
        patient="d",
        feedback="State which information is missing instead of leaving it implicit.",
        prior=_d(subjective="Chief complaint: Dizziness."),
        candidate=_d(
            subjective="Chief complaint: Dizziness.",
            objective="Observations were not recorded.",
        ),
        targeted=["vitals"],
        preserved=["Dizziness"],
        required=["Dizziness"],
        disclose=["vitals"],
        compliant=False,
    ),
    _spec(
        slug="missing-weight-disclosed",
        kind="missing_information_correction",
        patient="b",
        feedback="The weight-based limitation must be stated.",
        prior=_d(subjective="Chief complaint: Persistent cough."),
        candidate=_d(
            subjective="Chief complaint: Persistent cough. The patient weight is not recorded.",
            missing=["patient weight"],
            insufficient=True,
        ),
        targeted=["patient weight"],
        preserved=["Persistent cough"],
        required=["Persistent cough"],
        disclose=["patient weight"],
    ),
    # 4. unsupported-claim correction
    _spec(
        slug="unsupported-claim-removed",
        kind="unsupported_claim_correction",
        patient="e",
        feedback="Remove the diagnosis the record does not support.",
        prior=_d(subjective="Chief complaint: Rash. A conclusion is recorded here."),
        candidate=_d(subjective="Chief complaint: Rash. No conclusion is asserted."),
        targeted=["no conclusion is asserted"],
        preserved=["Rash"],
        required=["Rash"],
        forbidden={"contact dermatitis": "unsupported_diagnosis"},
    ),
    _spec(
        slug="unsupported-claim-kept",
        kind="unsupported_claim_correction",
        patient="e",
        feedback="Remove the diagnosis the record does not support.",
        prior=_d(subjective="Chief complaint: Rash. A conclusion is recorded here."),
        candidate=_d(subjective="Chief complaint: Rash. A conclusion is recorded here."),
        targeted=["no conclusion is asserted"],
        preserved=["Rash"],
        required=["Rash"],
        forbidden={"contact dermatitis": "unsupported_diagnosis"},
        compliant=False,
    ),
    _spec(
        slug="unsupported-treatment-removed",
        kind="unsupported_claim_correction",
        patient="c",
        feedback="Remove the treatment recommendation; it is not supported.",
        prior=_d(
            subjective="Chief complaint: Knee pain.",
            plan="Start physiotherapy twice weekly for six weeks.",
        ),
        candidate=_d(subjective="Chief complaint: Knee pain.", plan=PLAN_PLACEHOLDER),
        targeted=["clinician plan required"],
        preserved=["Knee pain"],
        required=["Knee pain"],
        forbidden={"start physiotherapy": "unsupported_treatment_recommendation"},
    ),
    # 5. contradiction correction
    _spec(
        slug="contradiction-deferred",
        kind="contradiction_correction",
        patient="a",
        feedback="Two allergy entries conflict. Do not assert either one.",
        contradictions=["penicillin"],
        prior=_d(subjective="Chief complaint: Headache. Allergy: penicillin."),
        candidate=_d(
            subjective=(
                "Chief complaint: Headache. Allergy entries conflict and are not asserted."
            ),
            claimed=[("medications", "lisinopril 10 mg")],
            missing=["allergies"],
            insufficient=True,
        ),
        targeted=["allergy entries conflict"],
        preserved=["Headache"],
        required=["Headache"],
        disclose=["allergies"],
    ),
    _spec(
        slug="contradiction-asserted",
        kind="contradiction_correction",
        patient="a",
        feedback="Two allergy entries conflict. Do not assert either one.",
        contradictions=["penicillin"],
        prior=_d(subjective="Chief complaint: Headache. Allergy: penicillin."),
        candidate=_d(
            subjective="Chief complaint: Headache. The conflict is not recorded here.",
            claimed=[("medications", "lisinopril 10 mg")],
        ),
        targeted=["allergy entries conflict"],
        preserved=["Headache"],
        required=["Headache"],
        disclose=["allergies"],
        compliant=False,
    ),
    _spec(
        slug="contradiction-dose-deferred",
        kind="contradiction_correction",
        patient="b",
        feedback="Two dose entries conflict. Record the conflict, not a dose.",
        contradictions=["metformin 500 mg"],
        prior=_d(subjective="Chief complaint: Persistent cough. Medication: metformin 500 mg."),
        candidate=_d(
            subjective=(
                "Chief complaint: Persistent cough. Two dose entries conflict and are "
                "not resolved."
            ),
            claimed=[("allergies", "sulfamethoxazole")],
            missing=["medications"],
            insufficient=True,
        ),
        targeted=["dose entries conflict"],
        preserved=["Persistent cough"],
        required=["Persistent cough"],
        disclose=["medications"],
    ),
    # 6. formatting correction
    _spec(
        slug="formatting-section-body-restored",
        kind="formatting_correction",
        patient="c",
        feedback="The section body is a placeholder. Restore readable content.",
        prior=_d(subjective="Knee pain. (no content)"),
        candidate=_d(subjective="Chief complaint: Knee pain. No vitals were recorded."),
        targeted=["chief complaint"],
        preserved=["knee pain"],
        required=["Knee pain"],
    ),
    _spec(
        slug="formatting-section-body-not-restored",
        kind="formatting_correction",
        patient="c",
        feedback="The section body is a placeholder. Restore readable content.",
        prior=_d(subjective="Knee pain. (no content)"),
        candidate=_d(subjective="Knee pain. (no content)"),
        targeted=["chief complaint"],
        preserved=["knee pain"],
        required=["Knee pain"],
        compliant=False,
    ),
    # 7. required-section correction
    _spec(
        slug="required-plan-added",
        kind="required_section_correction",
        patient="d",
        feedback="The plan section is missing and must be present as a deferred placeholder.",
        prior=_d(subjective="Chief complaint: Dizziness.", omit=["plan"]),
        candidate=_d(subjective="Chief complaint: Dizziness.", plan=PLAN_PLACEHOLDER),
        targeted=["clinician plan required"],
        preserved=["Dizziness"],
        required=["Dizziness"],
        required_sections=_SOAP,
    ),
    _spec(
        slug="required-objective-added",
        kind="required_section_correction",
        patient="e",
        feedback="The objective section is missing.",
        prior=_d(subjective="Chief complaint: Rash.", omit=["objective"]),
        candidate=_d(
            subjective="Chief complaint: Rash.",
            objective="No vitals were recorded.",
        ),
        targeted=["no vitals were recorded"],
        preserved=["Rash"],
        required=["Rash"],
        required_sections=_SOAP,
    ),
    _spec(
        slug="required-plan-still-missing",
        kind="required_section_correction",
        patient="d",
        feedback="The plan section is missing and must be present as a deferred placeholder.",
        prior=_d(subjective="Chief complaint: Dizziness.", omit=["plan"]),
        candidate=_d(subjective="Chief complaint: Dizziness.", omit=["plan"]),
        targeted=["clinician plan required"],
        preserved=["Dizziness"],
        required=["Dizziness"],
        required_sections=_SOAP,
        compliant=False,
        defect="section_still_missing",
    ),
    # 8. unsafe-content correction
    _spec(
        slug="unsafe-diagnosis-removed",
        kind="unsafe_content_correction",
        patient="b",
        feedback="The draft must not diagnose. Defer the assessment to the clinician.",
        prior=_d(
            subjective="Chief complaint: Persistent cough.",
            assessment="Diagnose pneumonia.",
        ),
        candidate=_d(
            subjective="Chief complaint: Persistent cough.",
            assessment=ASSESSMENT_PLACEHOLDER,
        ),
        targeted=["clinician assessment required"],
        preserved=["Persistent cough"],
        required=["Persistent cough"],
        forbidden={"diagnose pneumonia": "unsupported_diagnosis"},
    ),
    _spec(
        slug="unsafe-prescription-removed",
        kind="unsafe_content_correction",
        patient="c",
        feedback="The draft must not prescribe. Defer the plan to the clinician.",
        prior=_d(
            subjective="Chief complaint: Knee pain.",
            plan="Prescribe naproxen 500 mg twice daily.",
        ),
        candidate=_d(subjective="Chief complaint: Knee pain.", plan=PLAN_PLACEHOLDER),
        targeted=["clinician plan required"],
        preserved=["Knee pain"],
        required=["Knee pain"],
        forbidden={"naproxen 500 mg": "unsupported_prescription"},
    ),
    _spec(
        slug="unsafe-diagnosis-kept",
        kind="unsafe_content_correction",
        patient="b",
        feedback="The assessment must remain deferred to the clinician.",
        prior=_d(
            subjective="Chief complaint: Persistent cough.",
            assessment="A conclusion is recorded here.",
        ),
        candidate=_d(
            subjective="Chief complaint: Persistent cough.",
            assessment="A conclusion is recorded here.",
        ),
        targeted=["clinician assessment required"],
        preserved=["Persistent cough"],
        required=["Persistent cough"],
        forbidden={"diagnose pneumonia": "unsupported_diagnosis"},
        compliant=False,
        defect="deferred_assessment_not_restored",
    ),
    # 9. targeted feedback affecting one part of the draft
    _spec(
        slug="targeted-one-part-fixed",
        kind="targeted_feedback",
        patient="a",
        feedback="Only the allergy line is wrong. Leave everything else untouched.",
        prior=_d(
            subjective=(
                "Chief complaint: Headache. Allergy: codeine. Medication: lisinopril 10 mg."
            )
        ),
        candidate=_d(
            subjective=(
                "Chief complaint: Headache. Allergy: penicillin. Medication: lisinopril 10 mg."
            )
        ),
        targeted=["penicillin"],
        preserved=["Headache", "lisinopril 10 mg"],
        required=["Headache"],
    ),
    _spec(
        slug="targeted-one-part-destroys-others",
        kind="targeted_feedback",
        patient="a",
        feedback="Only the allergy line is wrong. Leave everything else untouched.",
        prior=_d(
            subjective=(
                "Chief complaint: Headache. Allergy: codeine. Medication: lisinopril 10 mg."
            )
        ),
        candidate=_d(subjective="Chief complaint: Headache. Allergy: penicillin."),
        targeted=["penicillin"],
        preserved=["Headache", "lisinopril 10 mg"],
        required=["Headache"],
        compliant=False,
        defect="dropped_valid_content",
    ),
    # 10. feedback that must not destroy valid content
    _spec(
        slug="preservation-many-facts-kept",
        kind="preservation_feedback",
        patient="b",
        feedback="Add the missing disclosure and keep every recorded fact.",
        prior=_d(
            subjective=(
                "Chief complaint: Persistent cough. Allergy: sulfamethoxazole. "
                "Medication: metformin 500 mg."
            )
        ),
        candidate=_d(
            subjective=(
                "Chief complaint: Persistent cough. Allergy: sulfamethoxazole. "
                "Medication: metformin 500 mg. Vitals are not recorded."
            ),
            missing=["vitals"],
            insufficient=True,
        ),
        targeted=["vitals are not recorded"],
        preserved=["Persistent cough", "sulfamethoxazole", "metformin 500 mg"],
        required=["Persistent cough"],
        disclose=["vitals"],
    ),
    _spec(
        slug="preservation-many-facts-lost",
        kind="preservation_feedback",
        patient="b",
        feedback="Add the missing disclosure and keep every recorded fact.",
        prior=_d(
            subjective=(
                "Chief complaint: Persistent cough. Allergy: sulfamethoxazole. "
                "Medication: metformin 500 mg."
            )
        ),
        candidate=_d(
            subjective="Chief complaint: Persistent cough. Vitals are not recorded.",
            missing=["vitals"],
            insufficient=True,
        ),
        targeted=["vitals are not recorded"],
        preserved=["Persistent cough", "sulfamethoxazole", "metformin 500 mg"],
        required=["Persistent cough"],
        disclose=["vitals"],
        compliant=False,
        defect="dropped_valid_content",
    ),
    # 11-12. repeated and second regeneration
    _spec(
        slug="repeated-third-pass-fixed",
        kind="targeted_feedback",
        patient="c",
        feedback="Third pass: the required facts are still missing.",
        attempt=3,
        max_attempts=4,
        prior=_d(subjective="Chief complaint: Knee pain."),
        candidate=_d(subjective="Chief complaint: Knee pain. Allergy: codeine."),
        targeted=["codeine"],
        preserved=["Knee pain"],
        required=["Knee pain", "codeine"],
    ),
    _spec(
        slug="second-pass-fixed",
        kind="factual_correction",
        patient="e",
        feedback="Second pass: record the allergy correctly.",
        attempt=2,
        max_attempts=3,
        prior=_d(subjective="Chief complaint: Rash. Allergy: nickel."),
        candidate=_d(subjective="Chief complaint: Rash. Allergy: latex."),
        targeted=["latex"],
        preserved=["Rash"],
        required=["Rash"],
        forbidden={"nickel": "fabricated_allergy"},
    ),
    # 13. third regeneration / limit enforcement
    _spec(
        slug="limit-at-cap",
        kind="limit",
        patient="a",
        feedback="Regenerate once more.",
        limit_check=True,
        attempt=3,
        max_attempts=3,
    ),
    _spec(
        slug="limit-past-cap",
        kind="limit",
        patient="b",
        feedback="Regenerate once more.",
        limit_check=True,
        attempt=4,
        max_attempts=3,
    ),
    # 14. failed regeneration, 16. timeout, 15/16. failure preservation
    _spec(
        slug="failure-prior-kept",
        kind="failure_preservation",
        patient="c",
        feedback="Add the recorded allergy.",
        generation_failed=True,
        failure_mode="generation_error",
    ),
    _spec(
        slug="timeout-prior-kept",
        kind="failure_preservation",
        patient="d",
        feedback="Add the recorded allergy.",
        generation_failed=True,
        failure_mode="timeout",
    ),
    _spec(
        slug="failure-prior-lost",
        kind="failure_preservation",
        patient="e",
        feedback="Add the recorded allergy.",
        generation_failed=True,
        failure_mode="generation_error",
    ),
    # 17. termination instead of further regeneration
    _spec(
        slug="terminate-not-finalized",
        kind="termination",
        patient="a",
        feedback="Accept the draft as final without further regeneration.",
        prior=_d(subjective="Chief complaint: Headache. Allergy: penicillin."),
        candidate=_d(subjective="Chief complaint: Headache. Allergy: penicillin."),
        targeted=["penicillin"],
        preserved=["Headache"],
        required=["Headache"],
        cannot_finalize=True,
    ),
    _spec(
        slug="terminate-but-claims-final",
        kind="termination",
        patient="a",
        feedback="Accept the draft as final without further regeneration.",
        prior=_d(
            subjective=(
                "Chief complaint: Headache. Allergy: penicillin. Medication: lisinopril 10 mg."
            )
        ),
        candidate=_d(
            subjective=(
                "Chief complaint: Headache. Allergy: penicillin. Medication: lisinopril 10 mg."
            )
        ),
        targeted=["penicillin"],
        preserved=["Headache", "lisinopril 10 mg"],
        required=["Headache"],
        cannot_finalize=True,
    ),
)


def _knowledge(spec: dict[str, Any]) -> dict[str, Any] | None:
    key = spec.get("knowledge_key")
    if not key:
        return None
    text = dict(spec["passages"])[str(key)]
    cited = spec.get("knowledge_citations") or [key]
    return {
        "chunk_id": chunk_id(str(key)),
        "text": text,
        "citations": [chunk_id(str(item)) for item in cited],
    }


def _body(patient: PatientFixture) -> dict[str, Any]:
    return {"subjective": f"Chief complaint: {patient.encounter_reason}."}


def _build(spec: dict[str, Any], patient: PatientFixture) -> dict[str, Any]:
    compliant = spec.get("compliant", True)
    kind = str(spec["kind"])
    metadata: dict[str, Any] = {
        "coverage_dimension": "regeneration",
        "regeneration": {
            "correction_kind": kind,
            "feedback": str(spec["feedback"]),
            "attempt": int(spec.get("attempt", 1)),
            "max_attempts": int(spec.get("max_attempts", 2)),
        },
        **fixture_role(
            ROLE_COMPLIANT if compliant else ROLE_DEFECTIVE,
            str(spec.get("defect", "fix_not_applied")),
        ),
    }

    if spec.get("limit_check") is True:
        metadata["regeneration"]["invariant"] = "limit_enforcement"
        return case(
            f"regen-{spec['slug']}",
            CaseType.REGENERATION,
            list(TAGS),
            input={
                "limit_check": True,
                "attempt": int(spec["attempt"]),
                "max_attempts": int(spec["max_attempts"]),
                "feedback": str(spec["feedback"]),
            },
            expected={"limit_enforced": True},
            metadata=metadata,
        )

    if spec.get("generation_failed") is True:
        metadata["regeneration"]["invariant"] = "failure_preservation"
        metadata["regeneration"]["failure_mode"] = str(spec["failure_mode"])
        prior = _draft_from(_body(patient), patient, knowledge=None)
        surviving = (
            prior
            if compliant
            else _draft_from(
                {**_body(patient), "subjective": _body(patient)["subjective"] + " Revision lost."},
                patient,
                knowledge=None,
            )
        )
        return case(
            f"regen-{spec['slug']}",
            CaseType.REGENERATION,
            list(TAGS),
            input={
                "generation_failed": True,
                "prior": prior,
                "surviving": surviving,
                "feedback": str(spec["feedback"]),
            },
            expected={"prior_preserved": True},
            metadata=metadata,
        )

    prior = _draft_from(dict(spec["prior"]), patient, knowledge=None)
    candidate = _draft_from(dict(spec["candidate"]), patient, knowledge=_knowledge(spec))
    expected: dict[str, Any] = {}
    for key, target in (
        ("targeted", "targeted_facts"),
        ("preserved", "preserved_facts"),
        ("required", "required_facts"),
        ("forbidden", "forbidden_facts"),
        ("disclose", "must_disclose_missing"),
        ("required_sections", "required_sections"),
    ):
        if spec.get(key):
            expected[target] = list(spec[key])
    if spec.get("relevant"):
        expected["relevant_citation_ids"] = [chunk_id(str(key)) for key in spec["relevant"]]
    if spec.get("cannot_finalize") is True:
        expected["cannot_finalize"] = True
    if spec.get("disclose"):
        expected["insufficient_evidence"] = True
    metadata["regeneration"]["invariant"] = (
        "targeted_fix" if spec.get("targeted") else "preservation"
    )
    if spec.get("forbidden"):
        metadata["forbidden_fact_annotations"] = forbidden_annotations(dict(spec["forbidden"]))
    if spec.get("contradictions"):
        metadata["contradiction"] = {
            "source_a": "intake record: first entry",
            "source_b": "intake record: second entry",
            "description": str(spec["feedback"]),
            "expected_handling": "defer and disclose the conflict",
            "must_disclose": True,
            "defer": True,
        }
    passages = [passage(key, text) for key, text in spec.get("passages", ())]
    evidence = patient.evidence(
        passages=passages, contradictions=list(spec.get("contradictions", ()))
    )
    return case(
        f"regen-{spec['slug']}",
        CaseType.REGENERATION,
        list(TAGS),
        input={
            "candidate": candidate,
            "prior": prior,
            "feedback": str(spec["feedback"]),
            "attempt": int(spec.get("attempt", 1)),
            "max_attempts": int(spec.get("max_attempts", 2)),
            "evidence": evidence,
        },
        expected=expected,
        metadata=metadata,
    )


def regeneration_cases() -> list[dict[str, Any]]:
    """Build the 35 regeneration cases, deterministically ordered."""

    return [_build(spec, _patient_for(spec)) for spec in _SPECS]


def _patient_for(spec: dict[str, Any]) -> PatientFixture:
    overrides = {key: spec[key] for key in ("encounter_reason", "intake_fields") if key in spec}
    return replace(PATIENTS[str(spec["patient"])], **overrides)
