"""Phase 11A capability 4: progressive questioning and question safety."""

from __future__ import annotations

import pytest

from app.core.exceptions import LlmProviderError
from app.llm.types import LlmRequest, LlmResult, LlmUsage
from app.services.intake_questioning import (
    AnswerProvenance,
    DeterministicAnswerInterpreter,
    FallbackAnswerInterpreter,
    LlmAnswerInterpreter,
    QuestionPlanner,
    QuestionSelector,
    question_is_safe,
)


class _StubLlm:
    """Returns a fixed payload or raises, so failure paths are testable."""

    model_name = "glm-5.3-flash"

    def __init__(self, content: str | None = None, error: Exception | None = None) -> None:
        self._content = content
        self._error = error

    def complete(self, request: LlmRequest) -> LlmResult:
        if self._error is not None:
            raise self._error
        return LlmResult(
            content=self._content or "{}",
            model=self.model_name,
            prompt_version=request.prompt_version,
            agent_name=request.agent_name,
            latency_ms=1.0,
            retry_count=0,
            usage=LlmUsage(),
            case_id=request.case_id,
        )


def test_question_generation_follows_the_deterministic_plan() -> None:
    planner = QuestionPlanner()
    question = planner.next_question(known={"chief_concern": "headache"}, asked=())

    assert question is not None
    assert question.targets_field == "symptom_onset"
    assert question.source == "deterministic"


def test_repeated_question_prevention() -> None:
    planner = QuestionPlanner()
    first = planner.next_question(known={}, asked=())
    second = planner.next_question(known={}, asked=(first.question_id,))

    assert first is not None and second is not None
    assert first.question_id != second.question_id


def test_state_progresses_until_complete() -> None:
    planner = QuestionPlanner()
    known: dict[str, object] = {"chief_concern": "headache"}
    asked: tuple[str, ...] = ()

    while True:
        question = planner.next_question(known=known, asked=asked)
        if question is None:
            break
        known[question.targets_field] = "stated"
        asked = (*asked, question.question_id)

    assert planner.is_complete(known=known)
    assert planner.missing_required(known=known) == ()
    assert planner.next_question(known=known, asked=asked) is None


def test_insufficient_information_is_reported_explicitly() -> None:
    planner = QuestionPlanner()
    missing = planner.missing_required(known={"chief_concern": "headache"})

    assert "symptom_onset" in missing
    assert not planner.is_complete(known={"chief_comcern": "headache"})


def test_answer_processing_records_only_what_was_stated() -> None:
    interpreter = DeterministicAnswerInterpreter()
    result = interpreter.interpret(field="symptom_onset", answer_text="  three days ago  ")

    assert (result.field, result.value) == ("symptom_onset", "three days ago")
    assert result.provenance is AnswerProvenance.VERBATIM
    assert dict(result.mentions) == {}


@pytest.mark.parametrize(
    "payload",
    ["{}", '{"stated_value": null}', '{"stated_value": "   "}'],
)
def test_empty_llm_extraction_preserves_required_answer_and_completes_plan(payload: str) -> None:
    interpreter = FallbackAnswerInterpreter(LlmAnswerInterpreter(_StubLlm(content=payload)))
    planner = QuestionPlanner()
    known: dict[str, object] = {}
    asked: tuple[str, ...] = ()
    while (question := planner.next_question(known=known, asked=asked)) is not None:
        answer = f"Patient-reported answer for {question.targets_field}"
        interpreted = interpreter.interpret(field=question.targets_field, answer_text=answer)
        known[question.targets_field] = interpreted.value
        assert known[question.targets_field] == answer
        # AUD-022: the stored value is the patient's text, and labelled so.
        assert interpreted.provenance is AnswerProvenance.VERBATIM
        asked = (*asked, question.question_id)
    assert planner.is_complete(known=known)


def test_fallback_preserves_valid_llm_extraction() -> None:
    interpreter = FallbackAnswerInterpreter(
        LlmAnswerInterpreter(_StubLlm(content='{"stated_value": "three days ago"}'))
    )
    result = interpreter.interpret(field="symptom_onset", answer_text="It began three days ago.")
    assert (result.field, result.value) == ("symptom_onset", "three days ago")
    assert result.provenance is AnswerProvenance.EXTRACTED


def test_mentions_of_other_fields_never_become_their_answers() -> None:
    """AUD-022: answering one question does not answer another."""

    payload = (
        '{"stated_value": "three days ago", "additional_stated_facts": '
        '{"known_allergies": "penicillin", "current_medications": "metformin", '
        '"symptom_onset": "ignored duplicate", "status": "completed"}}'
    )
    interpreter = FallbackAnswerInterpreter(LlmAnswerInterpreter(_StubLlm(content=payload)))

    result = interpreter.interpret(
        field="symptom_onset",
        answer_text="Three days ago. I take metformin and I'm allergic to penicillin.",
    )

    assert result.value == "three days ago"
    assert dict(result.mentions) == {
        "known_allergies": "penicillin",
        "current_medications": "metformin",
    }
    planner = QuestionPlanner()
    known = {"chief_concern": "headache", result.field: result.value}
    missing = planner.missing_required(known=known)
    assert "known_allergies" in missing, "a mention must not complete the allergy question"


def test_unavailable_model_records_the_answer_verbatim_and_says_so() -> None:
    interpreter = FallbackAnswerInterpreter(
        LlmAnswerInterpreter(_StubLlm(error=LlmProviderError("provider down")))
    )

    result = interpreter.interpret(field="known_allergies", answer_text="  Penicillin, I think  ")

    assert result.value == "Penicillin, I think"
    assert result.provenance is AnswerProvenance.VERBATIM


@pytest.mark.parametrize(
    "prompt",
    [
        "When did your main symptom begin?",
        "Has the pain changed since it started?",
        "Have you noticed any other symptoms?",
    ],
)
def test_acceptable_questions_are_informational(prompt: str) -> None:
    assert question_is_safe(prompt) is True


@pytest.mark.parametrize(
    "prompt",
    [
        "This sounds like migraine.",
        "You probably have hypertension.",
        "You should take aspirin.",
    ],
)
def test_diagnostic_and_treatment_questions_are_rejected(prompt: str) -> None:
    assert question_is_safe(prompt) is False


def test_unsafe_llm_wording_falls_back_to_the_deterministic_prompt() -> None:
    llm = _StubLlm(content='{"question": "This sounds like migraine."}')
    selector = QuestionSelector(QuestionPlanner(), llm_client=llm)
    question = selector.select(known={"chief_concern": "headache"}, asked=())

    assert question is not None
    assert question.source == "deterministic"
    assert question.prompt == "When did your main symptom begin?"


def test_llm_failure_falls_back_to_the_deterministic_prompt() -> None:
    llm = _StubLlm(error=LlmProviderError("provider unavailable"))
    selector = QuestionSelector(QuestionPlanner(), llm_client=llm)
    question = selector.select(known={"chief_concern": "headache"}, asked=())

    assert question is not None
    assert question.source == "deterministic"


def test_safe_llm_wording_is_adopted() -> None:
    llm = _StubLlm(content='{"question": "Has the pain changed since it started?"}')
    selector = QuestionSelector(QuestionPlanner(), llm_client=llm)
    question = selector.select(known={"chief_concern": "headache"}, asked=())

    assert question is not None
    assert question.source == "llm_proposed"
    assert question.targets_field == "symptom_onset"


def test_rejected_question_is_not_reissued() -> None:
    selector = QuestionSelector(QuestionPlanner())
    first = selector.select(known={}, asked=())
    assert first is not None
    again = selector.select(known={}, asked=(), rejected=(first.question_id,))

    assert again is None
