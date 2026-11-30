"""Domain and citation validation for documentation drafts. Enforced in code.

Prose is grounded one claim (sentence) at a time: a claim that fails its own
check is withheld without discarding independently verified neighbours, and
every withheld claim and rejected citation is reported for review.

The system-written protocol section lives in :mod:`app.llm.protocol_references`
and plain-text rendering in :mod:`app.llm.draft_rendering`; both are
re-exported here, so this module remains the entry point.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from app.core.observability import observed
from app.llm.citation_grounding import CitationGroundingValidator
from app.llm.citation_snapshot import snapshot_cited_passages
from app.llm.draft_rendering import render_draft_content
from app.llm.fact_assertion import (
    FactClassification,
    FactEvidence,
    FactVerdict,
    analyze_text,
    classify_fact,
)
from app.llm.patient_grounding import (
    PatientRecordGroundingValidator,
    patient_record_evidence,
    record_conflicts,
)
from app.llm.protocol_references import PROTOCOL_SECTION, protocol_reference_section
from app.llm.schemas import (
    ClaimedFactOutput,
    DocumentationDraftOutput,
    DraftSectionOutput,
    FieldProvenance,
)
from app.llm.sentences import split_claims
from app.models.enums import ClinicalDocumentType
from app.orchestration.state import KnowledgeRetrievalResult, RecordsRetrievalResult

__all__ = [
    "PROTOCOL_SECTION",
    "GroundingReport",
    "allowed_chunk_ids",
    "allowed_patient_source_ids",
    "claim_fingerprint",
    "claimed_fact_is_grounded",
    "ground_documentation_draft",
    "protocol_reference_section",
    "record_fact_corpus",
    "render_draft_content",
]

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
_CITATION_FALLBACK = "Insufficient evidence to support this section. Clinician review required."
_RECORD_FALLBACK = (
    "Insufficient evidence in the available patient record; clinician review required."
)
_CONFLICT_DISCLOSURE = (
    "{field}: conflicting entries in the patient record; not asserted, clinician review required"
)


def claim_fingerprint(claim: str) -> str:
    """Stable identifier for a withheld claim without retaining its text."""
    return hashlib.sha256(claim.strip().encode("utf-8")).hexdigest()[:16]


@dataclass
class GroundingReport:
    """Auditable record of what grounding removed from a draft and why.

    Withheld text is never retained: the result lives in workflow state that
    the API can serve, so a withheld claim is identified by fingerprint only.
    """

    withheld_claims: list[dict[str, str]] = field(default_factory=list)
    rejected_citation_ids: list[str] = field(default_factory=list)
    record_conflicts: list[str] = field(default_factory=list)

    def withhold(self, section: str, claim: str, check: str, verdict: FactClassification) -> None:
        self.withheld_claims.append(
            {
                "section": section,
                "claim_sha256": claim_fingerprint(claim),
                "check": check,
                "verdict": verdict.verdict.value,
                "reason": verdict.reason.value,
            }
        )

    def reject_citations(self, citation_ids: list[str]) -> None:
        for item in citation_ids:
            if item not in self.rejected_citation_ids:
                self.rejected_citation_ids.append(item)

    def as_dict(self) -> dict[str, Any]:
        return {
            "withheld_claims": list(self.withheld_claims),
            "rejected_citation_ids": list(self.rejected_citation_ids),
            "record_conflicts": list(self.record_conflicts),
        }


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
    patient: Mapping[str, Any] = records.get("patient_context") or {}
    encounter: Mapping[str, Any] = records.get("encounter_context") or {}
    intake: Mapping[str, Any] = records.get("intake_context") or {}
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
    report = GroundingReport(record_conflicts=record_conflicts(records))

    sections = [
        _ground_section(item, chunk_ids, patient_ids, citation_validator, patient_validator, report)
        for item in draft.sections
    ]
    sections = _ensure_soap_sections(sections, draft.document_type)
    protocols = protocol_reference_section(knowledge)
    if protocols is not None:
        # Only the system writes this section; a model-written one is dropped.
        sections = [item for item in sections if item.name != PROTOCOL_SECTION]
        sections.append(protocols)
    # A fact survives grounding only when the authorized evidence positively
    # establishes it. A contradicted or unverifiable fact is dropped: keeping it
    # would let a negated record be restated as a positive finding.
    facts = [
        fact.model_dump(mode="json")
        for fact in draft.claimed_facts
        if claimed_fact_is_grounded(fact, evidence)
    ]

    missing = [item for item in draft.missing_information if item.strip()]
    for conflict in report.record_conflicts:
        if not any(item.casefold().startswith(f"{conflict}:") for item in missing):
            missing.append(_CONFLICT_DISCLOSURE.format(field=conflict))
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

    document_insufficient = (
        bool(draft.document_insufficient)
        or bool(report.withheld_claims)
        or bool(report.record_conflicts)
        or any(
            section.provenance
            in {
                FieldProvenance.INSUFFICIENT_EVIDENCE,
                FieldProvenance.CLINICIAN_REQUIRED,
                FieldProvenance.UNAVAILABLE,
            }
            for section in sections
        )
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
        "grounding_report": report.as_dict(),
        # What each citation pointed at, frozen with the draft (AUD-021).
        "cited_passages": snapshot_cited_passages(
            (cid for section in sections for cid in section.citation_ids), knowledge
        ),
    }


def _ground_section(
    section: DraftSectionOutput,
    chunk_ids: set[str],
    patient_ids: set[str],
    citation_validator: CitationGroundingValidator,
    patient_validator: PatientRecordGroundingValidator,
    report: GroundingReport,
) -> DraftSectionOutput:
    name = section.name.strip().casefold()
    report.reject_citations([item for item in section.citation_ids if item not in chunk_ids])
    if name in _JUDGMENT_SECTIONS:
        return _ground_judgment_section(
            section, name, chunk_ids, patient_ids, citation_validator, patient_validator
        )
    return _ground_prose_section(
        section, name, chunk_ids, patient_ids, citation_validator, patient_validator, report
    )


def _ground_prose_section(  # pylint: disable=too-many-arguments,too-many-positional-arguments,too-many-locals
    section: DraftSectionOutput,
    name: str,
    chunk_ids: set[str],
    patient_ids: set[str],
    citation_validator: CitationGroundingValidator,
    patient_validator: PatientRecordGroundingValidator,
    report: GroundingReport,
) -> DraftSectionOutput:
    """Keep each claim that passes its own checks; withhold and report the rest.

    Knowledge-provenance sections keep the original rule for every claim:
    valid cited passages must support it, and patient-domain claims must also
    be established by the record. Elsewhere, a citation cannot establish a
    patient assertion, so patient-domain claims are judged by the record and
    only general claims require citation support.
    """
    citations = [item for item in section.citation_ids if item in chunk_ids]
    sources = [item for item in section.patient_source_ids if item in patient_ids]
    provenance = section.provenance
    knowledge_section = provenance is FieldProvenance.KNOWLEDGE_EVIDENCE
    cited = bool(section.citation_ids) or knowledge_section
    claims = split_claims(section.text)
    if not cited:
        # A multi-sentence record entry restated in full is judged as one unit.
        claims = _merge_verbatim_runs(claims, patient_validator)
    if not claims:
        if provenance is FieldProvenance.PATIENT_RECORD and not sources:
            provenance = FieldProvenance.UNAVAILABLE
        return section.model_copy(
            update={
                "name": name,
                "provenance": provenance,
                "citation_ids": citations,
                "patient_source_ids": sources,
            }
        )

    # The evidence domain is decided on the whole section: splitting must not
    # strip the subject from a fragment such as "Penicillin allergy." that sits
    # next to a patient statement and turn it into general knowledge.
    patient_domain = analyze_text(section.text).requires_patient_evidence
    kept: list[str] = []
    citation_backed = False
    citation_failed = False
    for claim in claims:
        patient_claim = patient_domain or analyze_text(claim).requires_patient_evidence
        needs_citation = knowledge_section or (bool(section.citation_ids) and not patient_claim)
        needs_patient = (
            patient_claim
            or provenance is FieldProvenance.PATIENT_RECORD
            or bool(section.patient_source_ids)
            or not cited
        )
        if needs_citation:
            verdict = citation_validator.evaluate(
                section.model_copy(update={"text": claim})
            ).classification
            if verdict.verdict is not FactVerdict.SUPPORTED:
                report.withhold(name, claim, "citation", verdict)
                citation_failed = True
                continue
        if needs_patient:
            verdict = patient_validator.classify(claim, section.patient_source_ids)
            if verdict.verdict is not FactVerdict.SUPPORTED:
                report.withhold(name, claim, "patient_record", verdict)
                continue
        kept.append(claim)
        citation_backed = citation_backed or needs_citation

    if not kept:
        return DraftSectionOutput(
            name=name,
            text=_CITATION_FALLBACK if citation_failed else _RECORD_FALLBACK,
            provenance=FieldProvenance.INSUFFICIENT_EVIDENCE,
        )
    # Keep the model's line layout ("Label: value" per line) when dropping claims.
    separator = "\n" if "\n" in section.text.strip() else " "
    return DraftSectionOutput(
        name=name,
        text=section.text if len(kept) == len(claims) else separator.join(kept),
        provenance=provenance,
        citation_ids=citations if citation_backed else [],
        patient_source_ids=sources,
    )


def _merge_verbatim_runs(
    claims: list[str],
    patient_validator: PatientRecordGroundingValidator,
) -> list[str]:
    """Join consecutive sentences that together copy one whole record entry.

    The longest run wins. A run that does not copy a whole entry is left as
    separate sentences, so every other claim is still judged on its own.
    """
    merged: list[str] = []
    index = 0
    while index < len(claims):
        end = index + 1
        for stop in range(len(claims), index + 1, -1):
            if patient_validator.restates_record(" ".join(claims[index:stop])):
                end = stop
                break
        merged.append(" ".join(claims[index:end]))
        index = end
    return merged


def _ground_judgment_section(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    section: DraftSectionOutput,
    name: str,
    chunk_ids: set[str],
    patient_ids: set[str],
    citation_validator: CitationGroundingValidator,
    patient_validator: PatientRecordGroundingValidator,
) -> DraftSectionOutput:
    """Assessment and plan stay whole: clinical judgment is never salvaged claim by claim."""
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
        text = _CITATION_FALLBACK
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
        # Judgment sections never keep text on a verbatim match: a restated
        # record entry must not read as the model's own assessment or plan.
        and not patient_validator.supports(text, section.patient_source_ids, verbatim=False)
    ):
        text = _RECORD_FALLBACK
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

    return classify_fact(fact, evidence).verdict is FactVerdict.SUPPORTED
