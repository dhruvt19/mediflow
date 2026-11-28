"""Bounded evidence rendering and LLM proposal generation (Phase 11C-3).

The model is a bounded transformation layer: it receives only the evidence the
caller was already authorized to see, clearly delimited as DATA, and returns
structured output. It holds no database handle, no repository, no tool and no
authorization capability, so it cannot mutate patient state even if the
evidence tries to make it.

Failure is typed and propagates. Generation never silently degrades into an
empty success.
"""

from __future__ import annotations

from collections.abc import Sequence

from app.llm.prompts import CLINICAL_PROPOSAL_SYSTEM, CLINICAL_PROPOSAL_VERSION, wrap_data_block
from app.llm.schemas import ProposalDraftBatch
from app.llm.structured import complete_structured
from app.llm.types import LlmRequest
from app.schemas.clinical_proposal import ProposalKind
from app.schemas.patient_intake import HistoricalFact
from app.schemas.pre_visit_summary import HistoryBounds, InformationGap, SummaryConflict
from app.services.evidence_bounds import join_within

#: Second guard against a pathological prompt - history retrieval is already
#: bounded by the 11B limits, and this caps what ever reaches the model.
MAX_EVIDENCE_CHARS = 20_000


def render_proposal_evidence(
    *,
    facts: Sequence[HistoricalFact],
    gaps: Sequence[InformationGap],
    conflicts: Sequence[SummaryConflict],
    bounds: HistoryBounds,
    has_history: bool,
) -> str:
    """Render authorized evidence as a bounded, delimited DATA payload.

    Deterministic: the same evidence always renders identically. Every entry
    carries a source identifier so the model can cite it, and every source
    identifier is one the application can verify afterwards.

    Truncation is stated explicitly - a bounded package is never presented to
    the model as a complete record.
    """

    lines: list[str] = [
        "<RECORD_EVIDENCE>",
        f"has_history: {'yes' if has_history else 'no'}",
        (
            f"bounds: encounters<={bounds.encounter_limit} "
            f"truncated={bounds.encounters_truncated} "
            f"documents_per_encounter<={bounds.document_limit_per_encounter}"
        ),
        "",
        "FACTS (id | value | field | recorded_at | source_kind | status):",
    ]
    for fact in facts[: MAX_EVIDENCE_CHARS // 100]:
        source = _fact_source_id(fact)
        lines.append(
            f"- {source} | {fact.value} | {fact.field} | "
            f"{fact.recorded_at or 'date unknown'} | {fact.source_kind.value} | {fact.status.value}"
        )

    lines.append("")
    lines.append("INFORMATION GAPS (id | field | status):")
    if not gaps:
        lines.append("- none")
    for gap in gaps:
        lines.append(f"- gap:{gap.field} | {gap.field} | {gap.status.value}")

    lines.append("")
    lines.append("CONFLICTS (id | field | values):")
    if not conflicts:
        lines.append("- none")
    for conflict in conflicts:
        lines.append(f"- conflict:{conflict.field} | {conflict.field} | {list(conflict.values)}")

    if bounds.encounters_truncated:
        lines.append("")
        lines.append(
            "NOTE: this evidence is INCOMPLETE - the context limit was reached. "
            "Do not treat it as the patient's complete record."
        )
    lines.append("</RECORD_EVIDENCE>")
    return join_within(lines, MAX_EVIDENCE_CHARS, closing="</RECORD_EVIDENCE>")


def _fact_source_id(fact: HistoricalFact) -> str:
    """A citable identifier for one fact, in the shared source-ref grammar."""

    from app.llm.fact_assertion import document_source_ref, intake_source_ref

    if fact.document_id is not None:
        return document_source_ref(fact.document_id)
    if fact.intake_id is not None:
        return intake_source_ref(fact.intake_id, fact.field)
    return f"encounter:{fact.encounter_id}:reason"


class ClinicalProposalGenerator:
    """Generates proposal drafts from a bounded, authorized evidence payload."""

    def __init__(self, llm_client: object) -> None:
        self._llm = llm_client
        # Provenance read by ClinicalProposalService after ``generate`` (AUD-051):
        # live proposals used to be stored with ``llm_model = null``.
        self.provider_name: str | None = getattr(llm_client, "provider_name", None)
        self.model_name: str | None = getattr(llm_client, "model_name", None)
        self.prompt_sha256: str | None = None

    @property
    def prompt_version(self) -> str:
        return CLINICAL_PROPOSAL_VERSION

    def generate(self, *, evidence_payload: str) -> ProposalDraftBatch:
        """Return validated structured output, or raise a typed LLM error.

        There is deliberately no fallback batch: a provider failure is
        reported as one, and nothing is persisted. A fabricated "no proposals"
        result would misrepresent a failure as a finding.
        """

        request = LlmRequest(
            agent_name="clinical_proposal",
            prompt_version=CLINICAL_PROPOSAL_VERSION,
            system_prompt=(
                CLINICAL_PROPOSAL_SYSTEM
                + "\nThe kind property must be exactly one of: "
                + ", ".join(kind.value for kind in ProposalKind)
                + ". Do not invent other category names."
            ),
            user_prompt=wrap_data_block("RECORD_EVIDENCE", evidence_payload),
        )
        batch, result = complete_structured(self._llm, request, ProposalDraftBatch)
        # The model that actually answered, as reported by the provider.
        self.model_name = result.model or self.model_name
        self.provider_name = result.provider or self.provider_name
        self.prompt_sha256 = result.prompt_sha256
        return batch
