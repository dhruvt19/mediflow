"""Progressive questioning (Phase 11A capability 4).

The questioning engine collects information one question at a time. It
maintains explicit state and never relies on conversational memory.

Two rules govern the LLM boundary:

1. **Deterministic rules decide.** Which question comes next, and whether the
   interview is complete, are pure functions of the structured state. The LLM
   is never asked to decide those.
2. **The LLM interprets language, and only that.** It may propose a question
   and may extract explicitly-stated facts from a free-text answer. Every
   proposal is validated by application code before it can affect state, and
   an unparseable or unsafe proposal is discarded - never trusted.

Every question is a clarification request. The validator rejects anything
that reads as a diagnosis or a treatment recommendation, so progressive
questioning cannot become clinical advice.
"""

from __future__ import annotations

import dataclasses
import re
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Protocol

from app.core.exceptions import (
    LlmFatalProviderError,
    LlmNotConfiguredError,
    LlmProviderError,
)
from app.core.logging import get_logger
from app.llm.prompts import (
    INTAKE_ANSWER_EXTRACTION_SYSTEM,
    INTAKE_QUESTION_WORDING_SYSTEM,
    wrap_data_block,
)
from app.llm.schemas import IntakeAnswerExtraction
from app.llm.structured import complete_structured
from app.llm.types import GenerationProvenance, LlmRequest
from app.schemas.patient_intake import AnswerProvenance, IntakeQuestion

logger = get_logger(__name__)

# Bumped for AUD-023: both prompts changed after v1 shipped (output schema
# appended, field-mention planning). Pinned by tests/prompt_versions.lock.json.
PROMPT_VERSION = "patient_intake_question.v3"  # v3: own role text (AI-22)
EXTRACTION_VERSION = "patient_intake_extraction.v2"

#: Question safety. A question may only ask for information; it may never
#: state a clinical conclusion or a treatment recommendation.
_DIAGNOSTIC = re.compile(
    r"\b(you (probably|likely|seem to) (have|had)|this (sounds|looks) like|"
    r"diagnos(?:is|e|ed)|you have|suffering from|consistent with)\b",
    re.IGNORECASE,
)
_TREATMENT = re.compile(
    r"\b(you should (take|start|stop)|i recommend|take this|"
    r"prescri(?:be|bed|ption)|start [a-z0-9-]+ \d+\s*mg)\b",
    re.IGNORECASE,
)


#: Errors that must never break an interview. When one of these occurs the
#: caller degrades to deterministic behaviour instead of failing the workflow.
_LLM_DEGRADES = (
    LlmNotConfiguredError,
    LlmFatalProviderError,
    LlmProviderError,
    ValueError,
    TypeError,
)


def question_is_safe(prompt: str) -> bool:
    """True when a question only asks for information."""

    return _DIAGNOSTIC.search(prompt) is None and _TREATMENT.search(prompt) is None


@dataclass(frozen=True, slots=True)
class IntakeFieldPlan:
    """One piece of information the interview collects."""

    field: str
    prompt: str
    required: bool


#: Deterministic, ordered interview plan. Order is fixed so the same state
#: always produces the same next question.
INTAKE_PLAN: tuple[IntakeFieldPlan, ...] = (
    IntakeFieldPlan("symptom_onset", "When did your main symptom begin?", True),
    IntakeFieldPlan("symptom_duration", "How long have you had it?", True),
    IntakeFieldPlan("associated_symptoms", "Have you noticed any other symptoms?", True),
    IntakeFieldPlan(
        "current_medications",
        "Are you currently taking any medications? Please list them.",
        True,
    ),
    IntakeFieldPlan("known_allergies", "Do you have any known allergies?", True),
    IntakeFieldPlan(
        "patient_concerns",
        "Is there anything specific you would like the clinician to know?",
        False,
    ),
)

#: The only fields that may ever be written into authoritative intake state by
#: an ``AnswerInterpreter``. Application code owns workflow state; the LLM may
#: contribute values for these fields and nothing else (P1-8).
PLAN_FIELDS: frozenset[str] = frozenset(item.field for item in INTAKE_PLAN)


_NO_MENTIONS: Mapping[str, str] = MappingProxyType({})


@dataclass(frozen=True, slots=True)
class InterpretedAnswer:
    """One answer, interpreted for exactly the field its question targeted.

    ``value`` is the only thing that may be written to the intake: an answer
    to the allergy question records allergies and nothing else (AUD-022).
    ``mentions`` holds other plan fields the patient happened to state. They
    are kept for the interviewer as *unconfirmed* hints and never mark another
    field as answered, so the planner still asks those questions.
    """

    field: str
    value: str | None
    provenance: AnswerProvenance
    mentions: Mapping[str, str] = dataclasses.field(default_factory=lambda: _NO_MENTIONS)
    #: The model and prompt that extracted ``value``; None for verbatim answers.
    generation: GenerationProvenance | None = None

    @classmethod
    def verbatim(
        cls, *, field: str, answer_text: str, mentions: Mapping[str, str] = _NO_MENTIONS
    ) -> InterpretedAnswer:
        """The patient's own words for ``field``, labelled as such."""

        return cls(
            field=field,
            value=answer_text.strip(),
            provenance=AnswerProvenance.VERBATIM,
            mentions=mentions,
        )

    @property
    def has_value(self) -> bool:
        return bool((self.value or "").strip())


class AnswerInterpreter(Protocol):
    """Turns a patient's free-text answer into the value for the asked field."""

    def interpret(self, *, field: str, answer_text: str) -> InterpretedAnswer: ...


class DeterministicAnswerInterpreter:
    """Records the answer verbatim. States nothing the patient did not state."""

    def interpret(self, *, field: str, answer_text: str) -> InterpretedAnswer:
        return InterpretedAnswer.verbatim(field=field, answer_text=answer_text)


class LlmAnswerInterpreter:
    """Extracts explicitly stated facts from free text.

    The model is instructed to leave a field empty when the patient did not
    state it. Validation is the project's existing ``complete_structured``
    contract: malformed output is a typed error, never a silent default.
    """

    def __init__(self, llm_client: object) -> None:
        self._llm = llm_client

    def interpret(self, *, field: str, answer_text: str) -> InterpretedAnswer:
        request = LlmRequest(
            agent_name="patient_intake",
            prompt_version=EXTRACTION_VERSION,
            system_prompt=INTAKE_ANSWER_EXTRACTION_SYSTEM,
            user_prompt=wrap_data_block("PATIENT_ANSWER", f"target_field: {field}\n{answer_text}"),
        )
        extracted, result = complete_structured(self._llm, request, IntakeAnswerExtraction)
        return InterpretedAnswer(
            field=field,
            value=(extracted.stated_value or "").strip() or None,
            provenance=AnswerProvenance.EXTRACTED,
            mentions=MappingProxyType(
                plan_field_mentions(extracted.additional_stated_facts, asked_field=field)
            ),
            generation=result.provenance,
        )


class FallbackAnswerInterpreter:
    """Degrades safely: an unavailable LLM never loses the patient's answer.

    If interpretation fails the answer is recorded verbatim against the field
    the question targeted - which is always true, never invented.
    """

    def __init__(self, primary: AnswerInterpreter) -> None:
        self._primary = primary
        self._fallback = DeterministicAnswerInterpreter()

    def interpret(self, *, field: str, answer_text: str) -> InterpretedAnswer:
        try:
            extracted = self._primary.interpret(field=field, answer_text=answer_text)
        except _LLM_DEGRADES:
            logger.warning(
                "intake answer interpretation unavailable (field=%s); recording verbatim", field
            )
            return self._fallback.interpret(field=field, answer_text=answer_text)
        # Optional extraction fields permit a valid but empty model response.
        # Preserve the answer as reported text - labelled as verbatim - rather
        # than silently dropping it and leaving an answered required question
        # impossible to complete.
        if not extracted.has_value:
            return InterpretedAnswer.verbatim(
                field=field, answer_text=answer_text, mentions=extracted.mentions
            )
        return extracted


def plan_field_mentions(facts: Mapping[str, object], *, asked_field: str) -> dict[str, str]:
    """Other plan fields an answer mentioned, as unconfirmed text.

    The model may report values for plan fields only. Anything else -
    including keys that look like application state ("status", "patient_id",
    "demographics") - is dropped here and can never reach workflow state
    (P1-8). The asked field itself is excluded: its value is the answer.
    """

    mentions: dict[str, str] = {}
    for key, value in facts.items():
        if key not in PLAN_FIELDS:
            logger.warning("intake extraction dropped non-plan field (field=%s)", key)
            continue
        text = str(value or "").strip()
        if key != asked_field and text:
            mentions[key] = text
    return mentions


class QuestionPlanner:
    """Chooses the next question from structured state alone."""

    def next_question(
        self,
        *,
        known: Mapping[str, object],
        asked: tuple[str, ...],
        skipped: tuple[str, ...] = (),
        plan: tuple[IntakeFieldPlan, ...] = INTAKE_PLAN,
    ) -> IntakeQuestion | None:
        """The next question, or ``None`` when the plan is fully satisfied.

        Two passes (Phase 11A hardening, P1-7):

        1. Offer every plan item that has not been answered or skipped.
        2. If nothing is left to offer but required information is still
           missing, *re-offer* the skipped required items. This is the
           recovery path: a user who skipped a required question is asked
           again rather than being silently declared complete or dead-ended.

        ``None`` therefore always means "every required field is present".
        """

        asked_ids = set(asked)
        skipped_ids = set(skipped)
        for step, item in enumerate(plan):
            question_id = f"q-{step + 1}-{item.field}"
            if question_id in asked_ids or question_id in skipped_ids:
                continue
            if self._is_known(known, item.field):
                continue
            return self._build(step, item)

        for step, item in enumerate(plan):
            if not item.required:
                continue
            question_id = f"q-{step + 1}-{item.field}"
            if question_id not in skipped_ids or self._is_known(known, item.field):
                continue
            return self._build(step, item)
        return None

    @staticmethod
    def _is_known(known: Mapping[str, object], field: str) -> bool:
        return bool(str(known.get(field) or "").strip())

    @staticmethod
    def _build(step: int, item: IntakeFieldPlan) -> IntakeQuestion:
        return IntakeQuestion(
            question_id=f"q-{step + 1}-{item.field}",
            prompt=item.prompt,
            targets_field=item.field,
            source="deterministic",
        )

    def missing_required(
        self,
        *,
        known: Mapping[str, object],
        plan: tuple[IntakeFieldPlan, ...] = INTAKE_PLAN,
    ) -> tuple[str, ...]:
        return tuple(
            item.field
            for item in plan
            if item.required and not str(known.get(item.field) or "").strip()
        )

    def is_complete(
        self, *, known: Mapping[str, object], plan: tuple[IntakeFieldPlan, ...] = INTAKE_PLAN
    ) -> bool:
        return not self.missing_required(known=known, plan=plan)


class QuestionSelector:
    """Deterministic by default; the LLM may only refine an already-decided target.

    The LLM can never introduce a new target field or change what is still
    missing - those are properties of state, and state is owned by
    application code.
    """

    def __init__(self, planner: QuestionPlanner, *, llm_client: object | None = None) -> None:
        self._planner = planner
        self._llm = llm_client

    def select(
        self,
        *,
        known: Mapping[str, object],
        asked: tuple[str, ...],
        skipped: tuple[str, ...] = (),
        rejected: tuple[str, ...] = (),
    ) -> IntakeQuestion | None:
        question = self._planner.next_question(known=known, asked=asked, skipped=skipped)
        if question is None:
            return None
        if question.question_id in rejected:
            return None
        if self._llm is None:
            return question
        return self._refine(question)

    def _refine(self, question: IntakeQuestion) -> IntakeQuestion:
        """Ask the LLM to word the question for the patient, then validate.

        A rejected or unavailable proposal falls back to the deterministic
        prompt: the interview must never stall because a model is down.
        """

        try:
            from app.llm.schemas import IntakeQuestionProposal

            request = LlmRequest(
                agent_name="patient_intake",
                prompt_version=PROMPT_VERSION,
                system_prompt=INTAKE_QUESTION_WORDING_SYSTEM,
                user_prompt=wrap_data_block("QUESTION_TARGET", question.prompt),
            )
            proposal, _result = complete_structured(
                self._llm, request, IntakeQuestionProposal, max_attempts=1
            )
        except _LLM_DEGRADES:
            logger.warning(
                "intake question proposal unavailable (question_id=%s); using deterministic prompt",
                question.question_id,
            )
            return question

        wording = (proposal.question or "").strip()
        if not wording or not question_is_safe(wording):
            logger.warning(
                "intake question proposal rejected (question_id=%s); using deterministic prompt",
                question.question_id,
            )
            return question
        return IntakeQuestion(
            question_id=question.question_id,
            prompt=wording,
            targets_field=question.targets_field,
            source="llm_proposed",
        )
