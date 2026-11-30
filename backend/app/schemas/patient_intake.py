"""Phase 11A patient-intake API schemas and value objects.

These models are the explicit contract for the intake workflow. Every one is a
value object or a request/response model: nothing here performs I/O, and
nothing here interprets clinical meaning. Patient-reported information is
represented exactly as given - the models make no inference about severity,
onset or associated symptoms that the patient did not state.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from enum import Enum, StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.schemas.patient import Sex
from app.schemas.resource_budgets import (
    MAX_INTAKE_LIST_ITEMS,
    validate_intake_fields,
)

# ---------------------------------------------------------------------------
# 1. Patient identification
# ---------------------------------------------------------------------------


class ExtractionProvenance(BaseModel):
    """The model and exact prompt template that extracted an intake value (AUD-051)."""

    model_config = ConfigDict(frozen=True)

    provider: str | None = None
    model: str | None = None
    prompt_version: str | None = None
    prompt_sha256: str | None = None


class AnswerProvenance(StrEnum):
    """Where a recorded intake value came from (AUD-022).

    Shown to the reviewer so a value the model extracted can be told apart
    from the patient's own words recorded as typed.
    """

    #: The model read this value out of the answer (and nothing else).
    EXTRACTED = "model_extracted"
    #: The patient's answer, recorded verbatim because extraction was
    #: unavailable or returned nothing for the asked field.
    VERBATIM = "verbatim_answer"


class PatientMatchStatus(str, Enum):
    """Outcome of an identity attempt. ``AMBIGUOUS`` never implies ``MATCHED``."""

    MATCHED = "matched"
    NEW = "new"
    AMBIGUOUS = "ambiguous"


class PatientIdentity(BaseModel):
    """The identifiers supplied to identify a patient.

    Only identifiers that already exist on ``Patient`` are accepted. No
    sensitive identifier is invented to improve matching.
    """

    first_name: str | None = Field(default=None, min_length=1, max_length=255)
    last_name: str | None = Field(default=None, min_length=1, max_length=255)
    date_of_birth: date | None = None
    phone_number: str | None = Field(default=None, min_length=3, max_length=30)
    email: EmailStr | None = None


class PatientMatchCandidate(BaseModel):
    """One patient considered by the matcher, with its evidence."""

    patient_id: uuid.UUID
    first_name: str
    last_name: str
    date_of_birth: date
    matched_identifiers: tuple[str, ...]
    mismatched_identifiers: tuple[str, ...]


class PatientMatchResult(BaseModel):
    """The explicit matching result consumed by downstream workflow decisions.

    Internal matching scores are deliberately not exposed: the downstream
    decision needs a status and auditable evidence, not a number.
    """

    status: PatientMatchStatus
    candidates: tuple[PatientMatchCandidate, ...] = ()
    reason: str


class PatientIdentifyRequest(BaseModel):
    identity: PatientIdentity


class PatientIdentifyResponse(BaseModel):
    match: PatientMatchResult


# ---------------------------------------------------------------------------
# 2. Demographics
# ---------------------------------------------------------------------------


class Demographics(BaseModel):
    """Demographic/contact fields, exactly as the ``Patient`` model holds them."""

    first_name: str = Field(min_length=1, max_length=255)
    last_name: str = Field(min_length=1, max_length=255)
    date_of_birth: date
    sex: Sex
    phone_number: str = Field(min_length=3, max_length=30)
    email: EmailStr | None = None
    address: str | None = Field(default=None, max_length=500)

    @field_validator("date_of_birth")
    @classmethod
    def _validate_date_of_birth(cls, value: date) -> date:
        if value > date.today():
            raise ValueError("date_of_birth cannot be in the future.")
        return value


class PatientDemographicsSummary(BaseModel):
    """Demographics safe to surface in a retrieval result.

    Deliberately mirrors the Phase 4 ``PatientDemographicRow`` projection:
    ``phone_number``, ``email`` and ``address`` are contact/administrative
    fields and stay in the database. Do not widen this without revisiting that
    decision explicitly.
    """

    first_name: str
    last_name: str
    date_of_birth: date
    sex: Sex


class DemographicsStatus(str, Enum):
    """Whether each demographic item is known, missing, newly supplied or updated."""

    KNOWN = "known"
    MISSING = "missing"
    NEWLY_SUPPLIED = "newly_supplied"
    UPDATED = "updated"


class DemographicsReview(BaseModel):
    """What we already know, what is missing, and what just changed."""

    known: dict[str, object] = Field(default_factory=dict)
    missing: tuple[str, ...] = ()
    newly_supplied: tuple[str, ...] = ()
    updated: dict[str, tuple[object, object]] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# 3. New-patient symptom intake
# ---------------------------------------------------------------------------


class SymptomReport(BaseModel):
    """One patient-reported symptom, recorded only as stated.

    Every optional field stays ``None`` unless the patient explicitly
    provided it. The model never infers severity, location or associated
    symptoms.
    """

    name: str = Field(min_length=1, max_length=255)
    description: str = Field(default="", max_length=2000)
    onset: str | None = Field(default=None, max_length=255)
    duration: str | None = Field(default=None, max_length=255)
    severity: str | None = Field(default=None, max_length=255)
    patient_stated_associated_symptoms: tuple[str, ...] = Field(
        default=(), max_length=MAX_INTAKE_LIST_ITEMS
    )
    patient_stated_concerns: tuple[str, ...] = Field(default=(), max_length=MAX_INTAKE_LIST_ITEMS)


class SymptomIntake(BaseModel):
    """Structured patient-reported reason for the visit."""

    chief_concern: str = Field(min_length=1, max_length=2000)
    symptoms: tuple[SymptomReport, ...] = Field(default=(), max_length=MAX_INTAKE_LIST_ITEMS)

    @model_validator(mode="before")
    @classmethod
    def _validate_resource_budget(cls, value: object) -> object:
        return validate_intake_fields(value)


# ---------------------------------------------------------------------------
# 4. Progressive questioning
# ---------------------------------------------------------------------------


class IntakeCompletionStatus(str, Enum):
    """Explicit completion state of one intake session."""

    IN_PROGRESS = "in_progress"
    AWAITING_ANSWER = "awaiting_answer"
    READY_FOR_REVIEW = "ready_for_review"
    COMPLETED = "completed"
    ABANDONED = "abandoned"


class IntakeAnswer(BaseModel):
    """A patient's answer to one question, kept verbatim."""

    question_id: str = Field(min_length=1, max_length=64)
    answer_text: str = Field(min_length=1, max_length=4000)


class IntakeDecline(BaseModel):
    """An explicit decision not to answer a question.

    Skipping is a recorded human decision, never a silent default and never a
    route to completion. ``unavailable`` marks information the patient cannot
    provide, which is distinct from simply declining.
    """

    question_id: str = Field(min_length=1, max_length=64)
    targets_field: str = Field(min_length=1, max_length=64)
    reason: Literal["skipped", "unavailable"] = "skipped"


class IntakeQuestion(BaseModel):
    """One clarifying question. Always information-collecting, never diagnostic."""

    question_id: str = Field(min_length=1, max_length=64)
    prompt: str = Field(min_length=1, max_length=1000)
    targets_field: str = Field(min_length=1, max_length=64)
    source: Literal["deterministic", "llm_proposed"]


class IntakeState(BaseModel):
    """Explicit progressive-questioning state.

    This is the single source of truth for the interview. Conversational
    memory is never relied upon.
    """

    model_config = ConfigDict(frozen=True)

    session_id: uuid.UUID
    patient_id: uuid.UUID | None
    encounter_id: uuid.UUID | None
    flow: Literal["new_patient", "returning_patient"]
    known_information: dict[str, object] = Field(default_factory=dict)
    missing_information: tuple[str, ...] = ()
    questions_asked: tuple[IntakeQuestion, ...] = ()
    answers: tuple[IntakeAnswer, ...] = ()
    skipped_questions: tuple[IntakeDecline, ...] = ()
    current_question: IntakeQuestion | None = None
    completion_status: IntakeCompletionStatus = IntakeCompletionStatus.IN_PROGRESS
    #: Where each answered plan field's value came from (AUD-022).
    field_provenance: dict[str, AnswerProvenance] = Field(default_factory=dict)
    #: For values the model extracted: which provider/model and prompt (AUD-051).
    field_generation: dict[str, ExtractionProvenance] = Field(default_factory=dict)
    #: Other plan fields the patient mentioned while answering a different
    #: question. Shown to the interviewer; they never mark a field answered.
    unconfirmed_mentions: dict[str, str] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------


class IntakeStartRequest(BaseModel):
    """Start an intake session from a completed identification attempt."""

    identity: PatientIdentity
    reason_for_visit: str = Field(min_length=1, max_length=2000)
    #: Required only when the matcher returned ``NEW``.
    demographics: Demographics | None = None
    #: Required only when the matcher returned ``MATCHED``.
    resolved_patient_id: uuid.UUID | None = None


class IntakeSymptomRequest(BaseModel):
    symptoms: SymptomIntake


class IntakeAnswerRequest(BaseModel):
    answer: IntakeAnswer


class IntakeDeclineRequest(BaseModel):
    decline: IntakeDecline


class HistoricalFactStatus(str, Enum):
    """How a historical fact stands relative to other facts for the same field.

    ``UNKNOWN`` is not a synonym for "current": a fact whose date is not
    recorded cannot be ranked against the others, and nothing may infer a date
    to make it rankable.
    """

    CURRENT = "current"
    SUPERSEDED = "superseded"
    UNKNOWN = "unknown"


class HistoricalFactSourceKind(str, Enum):
    """Where a historical fact came from. Never conflated."""

    PATIENT_REPORTED = "patient_reported"
    CLINICIAN_DOCUMENTED = "clinician_documented"


class HistoricalFact(BaseModel):
    """One dated, provenance-bearing historical fact.

    Every field is explicit so a consumer can see where the fact came from and
    how much weight to give it. ``recorded_at`` is ``None`` when the source does
    not record a date - it is never invented.
    """

    value: str = Field(min_length=1, max_length=2000)
    field: str = Field(min_length=1, max_length=64)
    #: When the source record was created. ``None`` when the source has no date.
    recorded_at: datetime | None = None
    encounter_id: uuid.UUID
    intake_id: uuid.UUID | None = None
    document_id: uuid.UUID | None = None
    source_kind: HistoricalFactSourceKind
    status: HistoricalFactStatus = HistoricalFactStatus.UNKNOWN


class HistoryDocument(BaseModel):
    """One finalized clinical document attached to a prior encounter."""

    document_id: uuid.UUID
    content: str
    #: The document's own creation date. ``None`` when the source has no date -
    #: never substituted with extraction or request time.
    created_at: datetime | None = None


class PatientHistoryItem(BaseModel):
    """One prior encounter, with provenance for every fact it carries."""

    encounter_id: uuid.UUID
    reason: str
    created_at: datetime
    intake_id: uuid.UUID | None = None
    intake_fields: dict[str, object] = Field(default_factory=dict)
    documents: tuple[HistoryDocument, ...] = ()
    #: True when more finalized documents existed for this encounter than the
    #: per-encounter bound returned. Never a silent truncation.
    documents_truncated: bool = False


class PatientHistory(BaseModel):
    """Authorized, patient-scoped history. Nothing here is inferred.

    Contact details are deliberately absent: this mirrors the Phase 4
    ``PatientDemographicRow`` policy that contact/administrative fields stay in
    the database and do not enter a retrieval result.
    """

    patient_id: uuid.UUID
    demographics: PatientDemographicsSummary
    prior_encounters: tuple[PatientHistoryItem, ...] = ()
    medications: tuple[HistoricalFact, ...] = ()
    allergies: tuple[HistoricalFact, ...] = ()
    investigations: tuple[HistoricalFact, ...] = ()
    documented_diagnoses: tuple[HistoricalFact, ...] = ()
    has_history: bool = False
    #: The bounds this result was produced under, so a consumer can tell a
    #: complete history from a bounded one.
    encounter_limit: int
    document_limit_per_encounter: int
    encounters_truncated: bool = False
    created_from: datetime | None = None
    created_to: datetime | None = None
    retrieved_at: datetime


class IntakeStateView(BaseModel):
    """What the UI needs to render one step of the interview."""

    #: The session's position in the intake state machine, so the client never
    #: has to infer the step from the question list.
    status: Literal[
        "identifying",
        "needs_demographics",
        "needs_symptoms",
        "questioning",
        "ready_for_review",
        "completed",
        "abandoned",
    ]
    state: IntakeState
    demographics_review: DemographicsReview | None = None
    history: PatientHistory | None = None
    match: PatientMatchResult | None = None
    #: What the interviewer already typed when identifying the patient, so the
    #: demographics and symptom steps start filled in instead of asking for
    #: the same details again (AUD-048). Values only pre-fill a form; nothing
    #: is recorded until that step is submitted.
    prefill: IntakePrefill | None = None


class IntakePrefill(BaseModel):
    """Details captured at the identify step, offered back to later steps."""

    model_config = ConfigDict(frozen=True)

    first_name: str | None = None
    last_name: str | None = None
    date_of_birth: date | None = None
    phone_number: str | None = None
    email: str | None = None
    reason_for_visit: str | None = None


class TransferIntakeToEncounterRequest(BaseModel):
    """Explicit link of a completed interview to one encounter's IntakeRecord.

    Completing the interview never creates this link. The clinician must name
    the target encounter; the server refuses cross-patient and silent creates.
    """

    encounter_id: uuid.UUID


class TransferIntakeToEncounterResponse(BaseModel):
    """Result of an explicit interview → encounter intake transfer."""

    session_id: uuid.UUID
    encounter_id: uuid.UUID
    intake_record_id: uuid.UUID
    patient_id: uuid.UUID
    replayed: bool = False
    view: IntakeStateView
