"""Phase 11B domain contracts: pre-visit clinical context & summary.

These are value objects and request/response schemas. Nothing here performs
I/O or interprets clinical meaning. They are deliberately *derived* types -
gaps, conflicts and claims are computed from evidence, never invented.

Vocabulary reuse (do not duplicate):

* ``FactVerdict`` / ``VerdictReason`` from :mod:`app.llm.fact_assertion` - the
  production grounding cascade shared with the evaluation harness.
* ``ClaimedFactField`` / ``FieldProvenance`` from :mod:`app.llm.schemas`.
* ``HistoricalFact`` / ``HistoricalFactStatus`` / ``HistoricalFactSourceKind``
  from :mod:`app.schemas.patient_intake` (Phase 11A).

The internal evidence reference strings produced by ``FactEvidence``
(``intake:{intake_id}:{field}``, ``document:{document_id}``) are carried for
traceability, but every API surface also exposes :class:`ClaimSource`, which
maps them to real clinical identifiers. Internal refs are never presented as
if they were clinical identifiers.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field

from app.llm.fact_assertion import FactVerdict, VerdictReason
from app.llm.schemas import ClaimedFactField, FieldProvenance
from app.schemas.patient_intake import (
    HistoricalFact,
    HistoricalFactSourceKind,
    HistoricalFactStatus,
)

# ---------------------------------------------------------------------------
# Information gaps
# ---------------------------------------------------------------------------


class InformationGapStatus(str, Enum):
    """Why a piece of information is absent. These are never collapsed."""

    #: The information has not been collected.
    NOT_ASKED = "not_asked"
    #: The patient was asked and declined to provide it.
    DECLINED = "declined"
    #: The information was requested but could not be obtained.
    UNAVAILABLE = "unavailable"
    #: The available record does not establish the fact.
    UNKNOWN = "unknown"


class InformationGapOrigin(str, Enum):
    """Whether the gap comes from the interview or from the record itself."""

    INTAKE = "intake"
    RECORD = "record"


class InformationGap(BaseModel):
    """One absent piece of information, with the reason it is absent.

    Derived, immutable, never persisted independently: the same evidence always
    produces the same gap.
    """

    model_config = ConfigDict(frozen=True)

    field: str = Field(min_length=1, max_length=64)
    status: InformationGapStatus
    origin: InformationGapOrigin
    detail: str = Field(default="", max_length=500)


# ---------------------------------------------------------------------------
# Claims and evidence
# ---------------------------------------------------------------------------


class ClaimSource(BaseModel):
    """Where one claim came from, in real clinical identifiers.

    This is what the API exposes; the internal ``FactEvidence`` reference
    string stays in :attr:`SummaryClaim.evidence_refs` for traceability.
    """

    model_config = ConfigDict(frozen=True)

    source_kind: HistoricalFactSourceKind
    encounter_id: uuid.UUID | None = None
    intake_id: uuid.UUID | None = None
    document_id: uuid.UUID | None = None
    recorded_at: datetime | None = None


class SummaryClaim(BaseModel):
    """One generated claim, together with how well the evidence supports it.

    Only claims whose ``verdict`` is :attr:`FactVerdict.SUPPORTED` are ever
    presented as established clinical fact. Everything else is retained in
    ``dropped_claims`` with its verdict and reason so nothing is silently lost.
    """

    model_config = ConfigDict(frozen=True)

    field: ClaimedFactField
    value: str = Field(min_length=1, max_length=500)
    source_id: str | None = None
    verdict: FactVerdict
    verdict_reason: VerdictReason
    #: Internal ``FactEvidence`` reference strings. Traceability only.
    evidence_refs: tuple[str, ...] = ()
    #: The same evidence expressed in clinical identifiers.
    provenance: tuple[ClaimSource, ...] = ()
    #: Temporal standing of the underlying fact.
    status: HistoricalFactStatus = HistoricalFactStatus.UNKNOWN

    @property
    def is_supported(self) -> bool:
        return self.verdict is FactVerdict.SUPPORTED


class SummaryConflict(BaseModel):
    """Divergent values for one semantic field.

    Deliberately carries **no** clinical explanation, reconciliation or
    preferred value beyond simple temporal ordering: the application reports
    the divergence, it does not practise medicine.
    """

    model_config = ConfigDict(frozen=True)

    field: str = Field(min_length=1, max_length=64)
    values: tuple[str, ...]
    #: Set only when the source dates establish a valid ordering.
    newer_value: str | None = None
    older_value: str | None = None
    source_dates: tuple[datetime | None, ...] = ()
    provenance: tuple[ClaimSource, ...] = ()
    reason: VerdictReason = VerdictReason.VALUE_CONFLICT


# ---------------------------------------------------------------------------
# History bounds
# ---------------------------------------------------------------------------


class HistoryBounds(BaseModel):
    """The bounds the summary was produced under.

    Echoed so a reader can always tell a complete history from a bounded one.
    """

    model_config = ConfigDict(frozen=True)

    encounter_limit: int
    document_limit_per_encounter: int
    encounters_truncated: bool = False
    created_from: datetime | None = None
    created_to: datetime | None = None
    retrieved_at: datetime


class GenerationStatus(str, Enum):
    """How the summary narrative came to exist."""

    #: The LLM produced validated structured output.
    GENERATED = "generated"
    #: The structured context is complete but no narrative could be produced.
    DEGRADED = "degraded"
    #: Generation failed outright; nothing was persisted.
    FAILED = "failed"


class PreVisitSummarySection(BaseModel):
    """One part of the summary narrative, with its provenance."""

    model_config = ConfigDict(frozen=True)

    name: str = Field(min_length=1, max_length=80)
    text: str = Field(default="", max_length=8000)
    provenance: FieldProvenance
    citation_ids: tuple[str, ...] = ()
    patient_source_ids: tuple[str, ...] = ()


# ---------------------------------------------------------------------------
# Summary artifacts
# ---------------------------------------------------------------------------


class PreVisitSummaryPayload(BaseModel):
    """The immutable content of a generated summary.

    This is what goes in the JSONB column. It is a clinical record, not a log,
    and is only ever read through the explicit response schema.
    """

    model_config = ConfigDict(frozen=True)

    generation_status: GenerationStatus
    narrative: str | None = None
    sections: tuple[PreVisitSummarySection, ...] = ()
    claims: tuple[SummaryClaim, ...] = ()
    dropped_claims: tuple[SummaryClaim, ...] = ()
    conflicts: tuple[SummaryConflict, ...] = ()
    gaps: tuple[InformationGap, ...] = ()
    facts: tuple[HistoricalFact, ...] = ()
    has_history: bool = False
    history_bounds: HistoryBounds
    #: Generated narrative sentences withheld because the record does not
    #: support them (AUD-010). Older summaries default to 0.
    withheld_narrative_sentences: int = 0


class PreVisitSummary(BaseModel):
    """One generated pre-visit summary: persisted columns plus content.

    Explicit response schema - the raw JSONB payload is never returned to a
    caller. Rows are append-only; regenerating produces a new row.
    """

    model_config = ConfigDict(frozen=True)

    id: uuid.UUID
    patient_id: uuid.UUID
    encounter_id: uuid.UUID | None = None
    #: Generation order metadata, not a mutable concurrency lock: rows are
    #: immutable, so there is nothing to lock.
    version: int
    payload: PreVisitSummaryPayload
    prompt_version: str | None = None
    #: AUD-051: which provider/model answered, and the prompt template's SHA-256.
    llm_provider: str | None = None
    llm_model: str | None = None
    prompt_sha256: str | None = None
    assertion_lexicon_version: str | None = None
    correlation_id: str | None = None
    created_by_id: uuid.UUID
    created_at: datetime

    @property
    def generation_status(self) -> GenerationStatus:
        return self.payload.generation_status


# ---------------------------------------------------------------------------
# Requests
# ---------------------------------------------------------------------------


class PreVisitSummaryRequest(BaseModel):
    """Generate a pre-visit summary for one patient."""

    patient_id: uuid.UUID
    encounter_id: uuid.UUID | None = None
    #: Optional intake session whose state is read - never mutated - to derive
    #: interview-level information gaps (asked / declined / unavailable).
    intake_session_id: uuid.UUID | None = None
    encounter_limit: int = Field(default=20, ge=1, le=50)
    created_from: datetime | None = None
    created_to: datetime | None = None
