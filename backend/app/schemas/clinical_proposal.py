"""Phase 11C-1 domain contract: clinical proposals and their decisions.

Phase 11B answers *"what does the record say?"*. Phase 11C answers *"what
workflow/review action could the clinician consider?"* - and the answer is a
**proposal**, never a clinical conclusion.

The model proposes. Application code validates. The clinician decides. The
application owns every state change.

Deliberate vocabulary reuse (see the 11C architecture rules): there is no
``ProposalEvidence`` / ``ProposalSource`` / ``ProposalGrounding`` type here.
Grounding and provenance are already represented by the Phase 11B vocabulary -
``FactVerdict``, ``VerdictReason``, ``ClaimSource``, ``SummaryConflict``,
``InformationGap``, ``FieldProvenance`` - and inventing a parallel set would
be the third evidence scheme in this codebase. A proposal *embeds* those value
objects rather than wrapping them.

These are value objects and contracts only: no I/O, no LLM, no persistence.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.llm.fact_assertion import FactVerdict, VerdictReason
from app.schemas.pre_visit_summary import ClaimSource, InformationGap, SummaryConflict

# ---------------------------------------------------------------------------
# Proposal kind
# ---------------------------------------------------------------------------


class ProposalKind(str, Enum):
    """What *kind* of workflow action is being proposed.

    The taxonomy is deliberately limited to review/confirmation work. There is
    no member for diagnosis, prescribing, dosage or treatment, so a proposal of
    that kind cannot be represented at all - the boundary is structural rather
    than a string check.
    """

    #: "Consider reviewing the medication list."
    REVIEW_MEDICATION_LIST = "review_medication_list"
    #: "The allergy field has not been established; consider asking the patient."
    CONFIRM_MISSING_INFORMATION = "confirm_missing_information"
    #: "Two medication records contain divergent values; consider reviewing them."
    RECONCILE_CONFLICTING_RECORDS = "reconcile_conflicting_records"
    #: "A required intake field remains unknown; consider confirming it."
    CONFIRM_DURING_VISIT = "confirm_during_visit"
    #: Anything else that is still a workflow/review action.
    OTHER_WORKFLOW_REVIEW = "other_workflow_review"


#: A proposal's language must stay advisory. These fragments are never
#: acceptable in proposal text because they assert a clinical conclusion or an
#: instruction rather than suggesting a review action. This is a deterministic
#: language guard - the real enforcement is the ``ProposalKind`` taxonomy plus
#: the grounding validator; this is the last line of defence, and it is a
#: string rule deliberately, not a model judgement.
_PROHIBITED_LANGUAGE = (
    "diagnose",
    "diagnosis",
    "prescribe",
    "prescription",
    "dosage",
    "dose",
    "start ",
    "stop ",
    "increase ",
    "decrease ",
    "the patient has",
    "the patient should",
    "risk score",
)


def is_advisory_language(action: str) -> bool:
    """True when ``action`` reads as a review suggestion, not a clinical order.

    Conservative on purpose: anything containing a prohibited fragment is
    rejected outright rather than graded. Absence of a prohibited fragment is
    not proof of safety - the grounding validator still decides whether the
    proposal is evidence-backed - but presence is proof of a boundary breach.
    """

    folded = action.casefold()
    return not any(fragment in folded for fragment in _PROHIBITED_LANGUAGE)


#: A clinician's modification is an adjustment to the *proposal*, not a
#: command channel into the database. These fragments would turn a decision
#: into a record mutation, so they are refused deterministically.
_PROHIBITED_MODIFICATION = (
    *_PROHIBITED_LANGUAGE,
    "update patient",
    "update the patient",
    "change medication",
    "delete allergy",
    "delete the allergy",
    "modify encounter",
    "change diagnosis",
    "change appointment",
    "write clinical document",
    "write the clinical document",
    "execute tool",
    "execute the tool",
    "run tool",
    "insert ",
    "delete from",
    "update ",
)


def is_safe_modification(modification: str) -> bool:
    """True when a clinician's modification stays inside the proposal.

    A modification is human-authored wording for the proposal itself. It is
    never an instruction to the application, and it is never a record change.
    """

    folded = modification.casefold()
    return not any(fragment in folded for fragment in _PROHIBITED_MODIFICATION)


# ---------------------------------------------------------------------------
# Status lifecycle
# ---------------------------------------------------------------------------


class ProposalStatus(str, Enum):
    """Lifecycle of one proposal.

    ``PROPOSED`` is the only non-terminal state. A decision moves the proposal
    to exactly one terminal status, and a terminal status accepts nothing -
    ``ACCEPTED -> REJECTED`` is not possible. History is never rewritten; a new
    decision on a decided proposal would require a new proposal.
    """

    PROPOSED = "proposed"
    ACCEPTED = "accepted"
    MODIFIED = "modified"
    REJECTED = "rejected"


#: The single authoritative transition policy, in the same shape as
#: ``PatientIntakeService.ALLOWED_INTAKE_TRANSITIONS`` and
#: ``EncounterService._ALLOWED_TRANSITIONS``. Every status change validates
#: against this table; there is no second rule set.
ALLOWED_PROPOSAL_TRANSITIONS: dict[ProposalStatus, frozenset[ProposalStatus]] = {
    ProposalStatus.PROPOSED: frozenset(
        {
            ProposalStatus.ACCEPTED,
            ProposalStatus.MODIFIED,
            ProposalStatus.REJECTED,
        }
    ),
    ProposalStatus.ACCEPTED: frozenset(),
    ProposalStatus.MODIFIED: frozenset(),
    ProposalStatus.REJECTED: frozenset(),
}

#: The three decisions a clinician may make. Each maps to exactly one terminal
#: status, so a decision can never resolve to an ambiguous outcome.
TERMINAL_PROPOSAL_STATUSES = frozenset(
    {
        ProposalStatus.ACCEPTED,
        ProposalStatus.MODIFIED,
        ProposalStatus.REJECTED,
    }
)


def transition_allowed(current: ProposalStatus, target: ProposalStatus) -> bool:
    """True when ``current -> target`` is declared by the policy."""

    return target in ALLOWED_PROPOSAL_TRANSITIONS[current]


class InvalidProposalTransitionError(ValueError):
    """A proposal status change is not declared by the transition policy."""


def require_transition(current: ProposalStatus, target: ProposalStatus) -> None:
    """Raise unless the transition is declared by the policy."""

    if not transition_allowed(current, target):
        raise InvalidProposalTransitionError(
            f"A proposal that is '{current.value}' cannot become '{target.value}'."
        )


# ---------------------------------------------------------------------------
# Model provenance
# ---------------------------------------------------------------------------


class ProposalProvenance(BaseModel):
    """Which model produced this proposal, and under which contract versions.

    Establishes reproducibility of a generation. Never holds secrets or API
    keys - only identifying metadata about the generation.
    """

    model_config = ConfigDict(frozen=True)

    llm_provider: str | None = None
    llm_model: str | None = None
    prompt_version: str | None = None
    #: AUD-051: SHA-256 of the prompt template that produced the proposal.
    prompt_sha256: str | None = None
    proposal_schema_version: str | None = None
    #: The grounding contract the evidence was checked against.
    assertion_lexicon_version: str | None = None


# ---------------------------------------------------------------------------
# Proposal
# ---------------------------------------------------------------------------


class ClinicalProposal(BaseModel):
    """One workflow/review suggestion, exactly as shown to the clinician.

    Immutable. It is a *proposal for a human to consider*, not a clinical
    finding and not an action: nothing in this object can change patient
    state, and nothing here asserts a diagnosis.

    ``grounding_verdict`` is the existing grounding verdict for the evidence
    the proposal rests on. A proposal whose evidence is not ``SUPPORTED`` is
    still representable - it must simply never be *presented* as grounded, and
    the model's rationale is not evidence.
    """

    model_config = ConfigDict(frozen=True)

    id: uuid.UUID
    patient_id: uuid.UUID
    encounter_id: uuid.UUID | None = None
    version: int = Field(ge=1)

    kind: ProposalKind
    #: The suggested review action, in conservative advisory language.
    action: str = Field(min_length=1, max_length=1000)
    #: Why the system suggests it. A rationale is **not** evidence.
    rationale: str = Field(default="", max_length=2000)

    grounding_verdict: FactVerdict
    grounding_reason: VerdictReason
    #: Where the supporting evidence came from, in clinical identifiers.
    evidence: tuple[ClaimSource, ...] = ()
    #: Internal ``FactEvidence`` reference strings. Traceability only.
    evidence_refs: tuple[str, ...] = ()
    #: Conflicting records the proposal is about, preserved verbatim.
    conflicts: tuple[SummaryConflict, ...] = ()
    #: Information gaps the proposal is about, preserved verbatim.
    gaps: tuple[InformationGap, ...] = ()

    status: ProposalStatus = ProposalStatus.PROPOSED
    proposer: ProposalProvenance

    correlation_id: str | None = None
    created_by_id: uuid.UUID
    created_at: datetime
    #: When the projection last changed (a decision advances it). ``None`` for
    #: a freshly generated proposal that no one has decided on yet.
    updated_at: datetime | None = None

    @property
    def is_decided(self) -> bool:
        return self.status in TERMINAL_PROPOSAL_STATUSES

    @property
    def is_grounded(self) -> bool:
        """Only a supported proposal may be presented as evidence-backed."""

        return self.grounding_verdict is FactVerdict.SUPPORTED


# ---------------------------------------------------------------------------
# Decision record
# ---------------------------------------------------------------------------


class ProposalDecision(BaseModel):
    """An immutable record of one clinician decision on one proposal.

    Deliberately an append-only *event* rather than a status overwrite: the
    proposal's status is a projection for fast reads, while this object is what
    lets you reconstruct what the clinician was actually shown, what evidence
    backed it, who reviewed it, and why they decided as they did.
    """

    model_config = ConfigDict(frozen=True)

    id: uuid.UUID
    proposal_id: uuid.UUID
    #: The version of the proposal this decision was made against. A decision
    #: recorded against a stale version is rejected, never applied silently.
    proposal_version: int = Field(ge=1)

    decision: ProposalStatus
    decided_by: uuid.UUID
    decided_at: datetime
    #: Required for rejection, optional otherwise.
    decision_reason: str | None = Field(default=None, max_length=2000)
    #: The clinician's replacement wording when the decision is ``MODIFIED``.
    modification: str | None = Field(default=None, max_length=1000)

    #: Snapshot of the proposal as shown, so history survives edits/audits.
    proposal_snapshot: ClinicalProposal

    correlation_id: str | None = None

    @field_validator("decision")
    @classmethod
    def _decision_must_be_terminal(cls, value: ProposalStatus) -> ProposalStatus:
        """A decision records an outcome, never the undecided state."""

        if value not in TERMINAL_PROPOSAL_STATUSES:
            raise ValueError(
                f"a decision must be one of {sorted(s.value for s in TERMINAL_PROPOSAL_STATUSES)}"
            )
        return value

    @model_validator(mode="after")
    def _fields_match_decision(self) -> ProposalDecision:
        """``modification`` and ``decision_reason`` must match the decision.

        A modified decision must carry the modification; any other decision
        must not. A rejected decision must carry a reason - mirroring the
        existing ``WorkflowResumeRequest`` requirement that a rejection is
        always explained. This keeps a decision record self-consistent, so
        history can never claim something it does not contain.
        """

        has_modification = bool(self.modification and self.modification.strip())
        if self.decision is ProposalStatus.MODIFIED and not has_modification:
            raise ValueError("a modified decision must include the modification")
        if self.decision is not ProposalStatus.MODIFIED and has_modification:
            raise ValueError("only a modified decision may carry a modification")
        if self.decision is ProposalStatus.REJECTED and not (
            self.decision_reason and self.decision_reason.strip()
        ):
            raise ValueError("a rejected decision must include a reason")
        return self


class ProposalDecisionRequest(BaseModel):
    """A clinician's decision submission.

    ``expected_version`` is the optimistic-concurrency guard: the decision is
    applied only if the proposal still carries that version, so a decision made
    against a stale view can never silently overwrite another clinician's.
    """

    decision: ProposalStatus
    expected_version: int = Field(ge=1)
    decision_reason: str | None = Field(default=None, max_length=2000)
    modification: str | None = Field(default=None, max_length=1000)

    @field_validator("decision")
    @classmethod
    def _decision_must_be_terminal(cls, value: ProposalStatus) -> ProposalStatus:
        if value not in TERMINAL_PROPOSAL_STATUSES:
            raise ValueError(
                f"a decision must be one of {sorted(s.value for s in TERMINAL_PROPOSAL_STATUSES)}"
            )
        return value

    @model_validator(mode="after")
    def _fields_match_decision(self) -> ProposalDecisionRequest:
        has_modification = bool(self.modification and self.modification.strip())
        has_reason = bool(self.decision_reason and self.decision_reason.strip())
        if self.decision is ProposalStatus.MODIFIED and not has_modification:
            raise ValueError("a modified decision must include the modification")
        if self.decision is not ProposalStatus.MODIFIED and has_modification:
            raise ValueError("only a modified decision may carry a modification")
        if self.decision is ProposalStatus.REJECTED and not has_reason:
            raise ValueError("a rejected decision must include a reason")
        if self.decision is ProposalStatus.ACCEPTED and has_reason:
            raise ValueError("an accepted decision may not carry a rejection reason")
        return self


class ProposalDecisionResponse(BaseModel):
    """What a decision returns: the updated projection plus the recorded event.

    The projection is what the UI reads next; the decision is the immutable
    history entry. Both are exposed so the caller can confirm exactly what was
    written without reaching for the mutable row later.
    """

    model_config = ConfigDict(frozen=True)

    proposal: ClinicalProposal
    decision: ProposalDecision


class ClinicalProposalGenerateRequest(BaseModel):
    """Generate workflow proposals for one patient.

    Every field is bounded. ``encounter_id`` scopes the evidence to one
    encounter; ``encounter_limit`` bounds how much history reaches the model,
    matching the 11B retrieval contract.
    """

    patient_id: uuid.UUID
    encounter_id: uuid.UUID | None = None
    encounter_limit: int = Field(default=20, ge=1, le=50)
