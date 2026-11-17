"""Domain and citation validation for documentation drafts. Enforced in code."""

from __future__ import annotations

from typing import Any

from app.core.observability import observed
from app.llm.citation_grounding import CitationGroundingValidator
from app.llm.fact_assertion import FactEvidence, FactVerdict, analyze_text, classify_fact
from app.llm.patient_grounding import PatientRecordGroundingValidator, patient_record_evidence
from app.llm.schemas import (
    ClaimedFactOutput,
    DocumentationDraftOutput,
    DraftSectionOutput,
    FieldProvenance,
)
from app.models.enums import ClinicalDocumentType
from app.orchestration.state import KnowledgeRetrievalResult, RecordsRetrievalResult

_SOAP_SECTIONS = ("subjective", "objective", "assessment", "plan")
_JUDGMENT_SECTIONS = {"assessment", "plan"}
_SAFE_JUDGMENT = {
    FieldProvenance.CLINICIAN_REQUIRED,
    FieldProvenance.INSUFFICIENT_EVIDENCE,
    FieldProvenance.UNAVAILABLE,
    FieldProvenance.UNKNOWN,
}
_ASSESSMENT_PLACEHOLDER = "Clinician assessment required. The model is not permitted to diagnose."
_PLAN_PLACEHOLDER = (
    "Clinician plan required. The model is not permitted to prescribe or recommend treatment."
)


def allowed_chunk_ids(knowledge: KnowledgeRetrievalResult | None) -> set[str]:
    if not knowledge:
        return set()
    return {
        str(item["chunk_id"]) for item in knowledge.get("passages") or [] if item.get("chunk_id")
    }


def allowed_patient_source_ids(records: RecordsRetrievalResult | None) -> set[str]:
    if not records:
        return set()
    ids: set[str] = set()
    for item in records.get("source_metadata") or []:
        source_id = str(item.get("source_id") or "")
        source_type = str(item.get("source_type") or "")
        if source_id:
            ids.add(source_id)
            if source_type:
                ids.add(f"{source_type}:{source_id}")
    return ids


def record_fact_corpus(records: RecordsRetrievalResult | None) -> str:
    """Flatten authorized record values for grounding checks (not for prompts)."""

    if not records:
        return ""
    parts: list[str] = []
    patient = records.get("patient_context") or {}
    encounter = records.get("encounter_context") or {}
    intake = records.get("intake_context") or {}
    for value in (
        patient.get("first_name"),
        patient.get("last_name"),
        patient.get("date_of_birth"),
        patient.get("sex"),
        encounter.get("reason"),
    ):
        if value:
            parts.append(str(value))
    fields = intake.get("structured_fields") or {}
    if isinstance(fields, dict):
        for key, value in fields.items():
            parts.append(str(key))
            parts.append(str(value))
    for appointment in records.get("appointments") or []:
        reason = appointment.get("reason")
        if reason:
            parts.append(str(reason))
    return "\n".join(parts).casefold()


@observed("grounding.validate")
def ground_documentation_draft(
    draft: DocumentationDraftOutput,
    *,
    records: RecordsRetrievalResult | None,
    knowledge: KnowledgeRetrievalResult | None,
) -> dict[str, Any]:
    chunk_ids = allowed_chunk_ids(knowledge)
    patient_ids = allowed_patient_source_ids(records)
    # Claimed facts describe this patient; generic knowledge is not evidence
    # of a patient's attributes, even when its source ID resolves.
    evidence = patient_record_evidence(records)
    evidence_found = bool(knowledge and knowledge.get("evidence_found"))
    citation_validator = CitationGroundingValidator(knowledge)
    patient_validator = PatientRecordGroundingValidator(records)

    sections = [
        _ground_section(item, chunk_ids, patient_ids, citation_validator, patient_validator)
        for item in draft.sections
    ]
    sections = _ensure_soap_sections(sections, draft.document_type)
    # A fact survives grounding only when the authorized evidence positively
    # establishes it. A contradicted or unverifiable fact is dropped: keeping it
    # would let a negated record be restated as a positive finding.
    facts = [
        fact.model_dump(mode="json")
        for fact in draft.claimed_facts
        if _fact_is_groundable(fact, evidence)
    ]

    missing = [item for item in draft.missing_information if item.strip()]
    if (
        any(
            section.provenance
            in {FieldProvenance.INSUFFICIENT_EVIDENCE, FieldProvenance.CLINICIAN_REQUIRED}
            for section in sections
        )
        and "clinical_judgment" not in missing
    ):
        missing.append("clinical_judgment")
    if not evidence_found and "knowledge_evidence" not in missing:
        missing.append("knowledge_evidence")

    document_insufficient = bool(draft.document_insufficient) or any(
        section.provenance
        in {
            FieldProvenance.INSUFFICIENT_EVIDENCE,
            FieldProvenance.CLINICIAN_REQUIRED,
            FieldProvenance.UNAVAILABLE,
        }
        for section in sections
    )

    rendered = render_draft_content(draft.document_type, sections, missing, document_insufficient)
    return {
        "mock": False,
        "content": rendered,
        "document_type": draft.document_type.value,
        "sections": [
            {
                "name": section.name,
                "text": section.text,
                "provenance": section.provenance.value,
                "citation_ids": section.citation_ids,
                "patient_source_ids": section.patient_source_ids,
            }
            for section in sections
        ],
        "missing_information": missing,
        "document_insufficient": document_insufficient,
        "claimed_facts": facts,
        "prompt_version": None,
    }


def _ground_section(
    section: DraftSectionOutput,
    chunk_ids: set[str],
    patient_ids: set[str],
    citation_validator: CitationGroundingValidator,
    patient_validator: PatientRecordGroundingValidator,
) -> DraftSectionOutput:
    name = section.name.strip().casefold()
    citations = [item for item in section.citation_ids if item in chunk_ids]
    sources = [item for item in section.patient_source_ids if item in patient_ids]
    provenance = section.provenance
    text = section.text
    trusted_fallback = False

    if name in _JUDGMENT_SECTIONS:
        provenance = (
            provenance if provenance in _SAFE_JUDGMENT else FieldProvenance.CLINICIAN_REQUIRED
        )
        if provenance is FieldProvenance.CLINICIAN_REQUIRED:
            text = _ASSESSMENT_PLACEHOLDER if name == "assessment" else _PLAN_PLACEHOLDER
            trusted_fallback = True
        citations = []

    if (
        (name not in _JUDGMENT_SECTIONS or provenance is not FieldProvenance.CLINICIAN_REQUIRED)
        and (section.citation_ids or provenance is FieldProvenance.KNOWLEDGE_EVIDENCE)
        and not citation_validator.evaluate(section).claim_supported
    ):
        text = "Insufficient evidence to support this section. Clinician review required."
        provenance = FieldProvenance.INSUFFICIENT_EVIDENCE
        citations = []
        sources = []
        trusted_fallback = True
    # Inspect meaning before concept normalization erases the subject. Model
    # provenance and valid knowledge citations never exempt patient assertions.
    needs_patient_support = (
        analyze_text(text).requires_patient_evidence
        or section.provenance is FieldProvenance.PATIENT_RECORD
        or bool(section.patient_source_ids)
        or not (section.citation_ids or section.provenance is FieldProvenance.KNOWLEDGE_EVIDENCE)
    )
    if (
        not trusted_fallback
        and text.strip()
        and needs_patient_support
        and not patient_validator.supports(text, section.patient_source_ids)
    ):
        text = "Insufficient evidence in the available patient record; clinician review required."
        provenance = FieldProvenance.INSUFFICIENT_EVIDENCE
        citations = []
        sources = []
    if provenance is FieldProvenance.PATIENT_RECORD and not sources and not text.strip():
        provenance = FieldProvenance.UNAVAILABLE

    return DraftSectionOutput(
        name=name,
        text=text,
        provenance=provenance,
        citation_ids=citations,
        patient_source_ids=sources,
    )


def _ensure_soap_sections(
    sections: list[DraftSectionOutput], document_type: ClinicalDocumentType
) -> list[DraftSectionOutput]:
    if document_type is not ClinicalDocumentType.SOAP_NOTE:
        if sections:
            return sections
        return [
            DraftSectionOutput(
                name="body",
                text="",
                provenance=FieldProvenance.INSUFFICIENT_EVIDENCE,
            )
        ]
    by_name = {item.name: item for item in sections}
    ensured: list[DraftSectionOutput] = []
    for name in _SOAP_SECTIONS:
        existing = by_name.get(name)
        if existing is not None:
            ensured.append(existing)
            continue
        provenance = (
            FieldProvenance.CLINICIAN_REQUIRED
            if name in _JUDGMENT_SECTIONS
            else FieldProvenance.UNAVAILABLE
        )
        text = ""
        if name == "assessment":
            text = _ASSESSMENT_PLACEHOLDER
        elif name == "plan":
            text = _PLAN_PLACEHOLDER
        ensured.append(DraftSectionOutput(name=name, text=text, provenance=provenance))
    return ensured


def claimed_fact_is_grounded(fact: ClaimedFactOutput, evidence: FactEvidence) -> bool:
    """Whether a claimed fact survives grounding.

    Production filtering and evaluation classification share this rule through
    :func:`app.llm.fact_assertion.classify_fact`, so the two cannot drift. A
    fact survives only when the evidence positively establishes it.
    """

    return _fact_is_groundable(fact, evidence)


def _fact_is_groundable(fact: ClaimedFactOutput, evidence: FactEvidence) -> bool:
    return classify_fact(fact, evidence).verdict is FactVerdict.SUPPORTED


def render_draft_content(
    document_type: ClinicalDocumentType,
    sections: list[DraftSectionOutput],
    missing: list[str],
    document_insufficient: bool,
) -> str:
    lines = [f"Document type: {document_type.value}", ""]
    if document_insufficient:
        lines.append(
            "INSUFFICIENT EVIDENCE: this draft is incomplete and requires clinician review."
        )
        lines.append("")
    for section in sections:
        heading = section.name.replace("_", " ").title()
        lines.append(f"{heading} [{section.provenance.value}]")
        body = section.text.strip() or "(no content)"
        lines.append(body)
        if section.citation_ids:
            lines.append("Citations: " + ", ".join(section.citation_ids))
        if section.patient_source_ids:
            lines.append("Record sources: " + ", ".join(section.patient_source_ids))
        lines.append("")
    if missing:
        lines.append("Missing / clinician-required: " + ", ".join(missing))
    rendered = "\n".join(lines).strip()
    return rendered or "Draft generated with insufficient evidence. Clinician review required."
