"""Plain-text rendering of a grounded documentation draft.

The rendered ``content`` is what a reviewer reads and what an approved draft
persists as the clinical document body. It is derived only from the grounded
sections, so nothing withheld by :mod:`app.llm.grounding` can reappear here.
"""

from __future__ import annotations

from app.llm.schemas import DraftSectionOutput
from app.models.enums import ClinicalDocumentType

__all__ = ["render_draft_content"]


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
