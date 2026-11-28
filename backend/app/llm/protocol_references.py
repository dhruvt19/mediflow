"""The system-written ``relevant_protocols`` section of a documentation draft.

Built from retrieval metadata, never by the model (independent audit AUD-002).
:mod:`app.llm.grounding` appends it to every grounded draft that found
relevant knowledge evidence and drops any model-written section of that name.
"""

from __future__ import annotations

from app.llm.schemas import DraftSectionOutput, FieldProvenance
from app.orchestration.state import KnowledgeRetrievalResult

__all__ = ["PROTOCOL_SECTION", "protocol_reference_section"]

PROTOCOL_SECTION = "relevant_protocols"
_PROTOCOL_LIMIT = 3
#: Cross-encoder logit above which a passage is more likely relevant than not.
#: Retrieval keeps borderline passages (cut-off -5.0) as evidence for review;
#: the draft cites only the clearly relevant ones...
_PROTOCOL_MIN_RERANK_SCORE = 0.0
#: ...except the single best match, which is cited whenever it cleared the
#: calibrated relevance cut-off (every off-topic query scored <= -9.2). A search
#: query worded as a list of symptoms and medicines ranks the right protocol
#: first but below 0, and the draft then lost its protocol references entirely.
_PROTOCOL_TOP_MATCH_FLOOR = -5.0
_PROTOCOL_PREAMBLE = (
    "Hospital protocols retrieved for clinician reference "
    "(not applied to this patient; review before use):"
)


def _metadata_text(value: object, limit: int = 120) -> str:
    return " ".join(str(value or "").split())[:limit]


def protocol_reference_section(
    knowledge: KnowledgeRetrievalResult | None,
) -> DraftSectionOutput | None:
    """Cite the retrieved protocols in the draft itself (independent audit AUD-002).

    Built by the system from retrieval metadata, never by the model, so it adds
    no patient assertion and no passage text: only which protocol sections were
    found relevant (above the retrieval relevance cut-off), with their chunk IDs.
    Passages without a title cannot be referenced readably and are skipped.
    """
    if not knowledge or not knowledge.get("evidence_found"):
        return None
    ranked = sorted(
        (item for item in knowledge.get("passages") or [] if item.get("chunk_id")),
        key=lambda item: item.get("final_rank") or 10**6,
    )
    lines: list[str] = []
    citations: list[str] = []
    documents: set[str] = set()
    for passage in ranked:
        title = _metadata_text(passage.get("title"))
        document = str(passage.get("document_id") or passage.get("chunk_id"))
        score = passage.get("rerank_score")
        if not title or document in documents:
            continue
        floor = _PROTOCOL_MIN_RERANK_SCORE if lines else _PROTOCOL_TOP_MATCH_FLOOR
        if isinstance(score, int | float) and score < floor:
            continue  # Retrievable, but not more likely relevant than not.
        documents.add(document)
        section = _metadata_text(passage.get("section"))
        reference = _metadata_text(passage.get("source_reference"))
        line = f"- {title}" + (f" — {section}" if section else "")
        lines.append(line + (f" ({reference})" if reference else ""))
        citations.append(str(passage["chunk_id"]))
        if len(lines) == _PROTOCOL_LIMIT:
            break
    if not lines:
        return None
    return DraftSectionOutput(
        name=PROTOCOL_SECTION,
        text="\n".join([_PROTOCOL_PREAMBLE, *lines]),
        provenance=FieldProvenance.KNOWLEDGE_EVIDENCE,
        citation_ids=citations,
    )
