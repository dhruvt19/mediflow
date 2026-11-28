"""Pre-visit summary generation (Phase 11B-5).

The LLM is a bounded transformation layer: it receives a payload built from
evidence the caller was already authorized to see, and returns structured
output. It holds no database handle, no repository, no tool and no
authorization capability, so it cannot mutate application state even if it is
prompt-injected into trying.

Failures are typed and propagate. Generation never silently degrades into an
empty successful result.
"""

from __future__ import annotations

from collections.abc import Sequence

from app.llm.prompts import (
    PRE_VISIT_SUMMARY_SYSTEM,
    PRE_VISIT_SUMMARY_VERSION,
    wrap_data_block,
)
from app.llm.schemas import PreVisitSummaryDraft
from app.llm.structured import complete_structured
from app.llm.types import GenerationProvenance, LlmRequest
from app.schemas.patient_intake import HistoricalFact
from app.schemas.pre_visit_summary import HistoryBounds, InformationGap, SummaryConflict
from app.services.evidence_bounds import join_within

#: Hard bound on what is placed in a prompt. History retrieval is already
#: bounded; this is the second guard against a pathological payload.
MAX_EVIDENCE_ITEMS = 200
MAX_EVIDENCE_CHARS = 40_000


def render_evidence_payload(
    *,
    facts: Sequence[HistoricalFact],
    conflicts: Sequence[SummaryConflict],
    gaps: Sequence[InformationGap],
    bounds: HistoryBounds,
    has_history: bool,
) -> str:
    """Render authorized evidence as a bounded DATA payload.

    Deterministic: the same evidence always renders identically. Includes only
    what the caller is authorized to see - this is assembled from the already
    bounded history, never from a fresh unbounded query.
    """

    lines: list[str] = [
        f"has_history: {'yes' if has_history else 'no'}",
        (
            "history_bounds: encounters<="
            f"{bounds.encounter_limit} truncated={bounds.encounters_truncated} "
            f"documents_per_encounter<={bounds.document_limit_per_encounter} "
            f"created_from={bounds.created_from} created_to={bounds.created_to}"
        ),
        "",
        "ESTABLISHED FACTS (value | field | recorded_at | source_kind | status):",
    ]
    for fact in list(facts)[:MAX_EVIDENCE_ITEMS]:
        lines.append(
            f"- {fact.value} | {fact.field} | {fact.recorded_at or 'date unknown'} | "
            f"{fact.source_kind.value} | {fact.status.value}"
        )

    lines.append("")
    lines.append("CONFLICTS (unresolved, do not reconcile):")
    if not conflicts:
        lines.append("- none")
    for conflict in conflicts[:MAX_EVIDENCE_ITEMS]:
        dates = ", ".join(str(item) if item else "date unknown" for item in conflict.source_dates)
        lines.append(f"- {conflict.field}: {list(conflict.values)} (dates: {dates})")

    lines.append("")
    lines.append("INFORMATION GAPS (not established; do not fill in):")
    if not gaps:
        lines.append("- none")
    for gap in gaps[:MAX_EVIDENCE_ITEMS]:
        lines.append(f"- {gap.field}: {gap.status.value}")

    return join_within(lines, MAX_EVIDENCE_CHARS)


class PreVisitSummaryGenerator:
    """Generates the structured summary draft from an authorized evidence payload."""

    def __init__(self, llm_client: object) -> None:
        self._llm = llm_client
        #: Provenance of the last successful generation (AUD-051).
        self.last_provenance: GenerationProvenance | None = None

    @property
    def prompt_version(self) -> str:
        return PRE_VISIT_SUMMARY_VERSION

    def generate(self, *, evidence_payload: str) -> PreVisitSummaryDraft:
        """Return validated structured output, or raise a typed LLM error.

        There is deliberately no fallback draft: a provider failure is
        reported as one, and the deterministic context is still returned by the
        caller with ``generation_status`` set accordingly.
        """

        request = LlmRequest(
            agent_name="pre_visit_summary",
            prompt_version=PRE_VISIT_SUMMARY_VERSION,
            system_prompt=PRE_VISIT_SUMMARY_SYSTEM,
            user_prompt=wrap_data_block("AUTHORIZED_EVIDENCE", evidence_payload),
        )
        draft, result = complete_structured(self._llm, request, PreVisitSummaryDraft)
        self.last_provenance = result.provenance
        return draft
