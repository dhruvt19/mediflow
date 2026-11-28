"""AUD-051: every AI artefact records provider, model, prompt version and prompt hash.

Database-free: the fake LLM answers; persistence is covered by
``test_ai_provenance_db.py``.
"""

from __future__ import annotations

import json
import re
from dataclasses import replace

from app.llm.fake import FakeLlmClient
from app.llm.prompt_fingerprint import template_sha256
from app.llm.prompts import (
    INTAKE_ANSWER_EXTRACTION_SYSTEM,
    INTAKE_QUESTION_WORDING_SYSTEM,
    PROMPT_DOCUMENTATION_DRAFT,
)
from app.llm.schemas import IntakeAnswerExtraction
from app.llm.structured import complete_structured
from app.llm.types import LlmRequest
from app.models.enums import ClinicalDocumentType
from app.schemas.patient_intake import AnswerProvenance
from app.services.documentation_agent import DocumentationAgent
from app.services.intake_answer_recording import record_interpreted_answer
from app.services.intake_questioning import (
    EXTRACTION_VERSION,
    PROMPT_VERSION,
    InterpretedAnswer,
    LlmAnswerInterpreter,
    QuestionPlanner,
    QuestionSelector,
)
from tests.test_prompt_version_lock import (
    _REVISION_STATE,
    _WORKFLOW_STATE,
    CapturingClient,
    _capture,
)

SHA256 = re.compile(r"^[0-9a-f]{64}$")


def _request(user_prompt: str, *, system: str = "system text") -> LlmRequest:
    return LlmRequest(
        agent_name="patient_intake",
        prompt_version=EXTRACTION_VERSION,
        system_prompt=system,
        user_prompt=user_prompt,
    )


def test_the_template_hash_ignores_the_requests_data_but_not_the_prompt() -> None:
    first = template_sha256(_request("patient A said fever"))
    second = template_sha256(_request("patient B said cough"))
    edited = template_sha256(_request("patient A said fever", system="system text, edited"))

    assert first == second
    assert first != edited
    assert SHA256.match(first)


def test_structured_completion_reports_provider_and_template_hash() -> None:
    client = FakeLlmClient(responses={EXTRACTION_VERSION: json.dumps({"stated_value": "fever"})})

    _extraction, result = complete_structured(client, _request("fever"), IntakeAnswerExtraction)

    assert result.provider == "fake"
    assert result.model == "fake-llm"
    assert result.prompt_version == EXTRACTION_VERSION
    assert result.prompt_sha256 is not None and SHA256.match(result.prompt_sha256)
    assert result.provenance.prompt_sha256 == result.prompt_sha256


def test_documentation_drafts_carry_full_provenance() -> None:
    draft = DocumentationAgent(FakeLlmClient()).generate(_WORKFLOW_STATE)  # type: ignore[arg-type]

    assert draft["prompt_version"] == PROMPT_DOCUMENTATION_DRAFT
    assert draft["llm_model"] == "fake-llm"
    assert draft["llm_provider"] == "fake"
    assert SHA256.match(draft["prompt_sha256"])


def test_the_model_cannot_choose_the_document_type() -> None:
    """AI-19: the request asks for a SOAP note; a referral letter is not accepted."""

    body = {
        "document_type": "referral_letter",
        "sections": [{"name": "summary", "text": "Refer to cardiology.", "provenance": "unknown"}],
    }
    client = FakeLlmClient(responses={PROMPT_DOCUMENTATION_DRAFT: json.dumps(body)})

    agent = DocumentationAgent(client, required_document_type=ClinicalDocumentType.SOAP_NOTE)
    draft = agent.generate(_WORKFLOW_STATE)  # type: ignore[arg-type]

    assert draft["document_type"] == "soap_note"
    names = {section["name"] for section in draft["sections"]}
    assert {"subjective", "objective", "assessment", "plan"} <= names


def test_revisions_after_feedback_carry_provenance_too() -> None:
    draft = DocumentationAgent(FakeLlmClient()).generate(_REVISION_STATE)  # type: ignore[arg-type]

    assert draft["llm_provider"] == "fake"
    assert SHA256.match(draft["prompt_sha256"])


def test_extracted_intake_values_record_which_model_and_prompt_produced_them() -> None:
    client = FakeLlmClient(responses={EXTRACTION_VERSION: json.dumps({"stated_value": "Monday"})})
    interpreted = LlmAnswerInterpreter(client).interpret(
        field="symptom_onset", answer_text="It started on Monday."
    )
    state: dict[str, object] = {}

    record_interpreted_answer(state, interpreted)

    assert interpreted.provenance is AnswerProvenance.EXTRACTED
    generation = state["field_generation"]["symptom_onset"]  # type: ignore[index]
    assert generation["provider"] == "fake"
    assert generation["prompt_version"] == EXTRACTION_VERSION
    assert SHA256.match(generation["prompt_sha256"])

    # A later verbatim answer is the patient's own words: no model provenance.
    record_interpreted_answer(
        state, InterpretedAnswer.verbatim(field="symptom_onset", answer_text="Since Monday morning")
    )
    assert "symptom_onset" not in state["field_generation"]  # type: ignore[operator]


def test_question_wording_has_its_own_prompt() -> None:
    """AI-22: wording no longer reuses the extraction prompt's role text."""

    request = _capture(
        lambda llm: QuestionSelector(QuestionPlanner(), llm_client=llm).select(known={}, asked=())
    )

    assert request.prompt_version == PROMPT_VERSION
    assert request.system_prompt.startswith(INTAKE_QUESTION_WORDING_SYSTEM)
    assert INTAKE_ANSWER_EXTRACTION_SYSTEM not in request.system_prompt
    assert "extract ONLY facts" not in request.system_prompt


def test_the_capture_client_never_reaches_a_provider() -> None:
    # Guards the helper this module borrows from the prompt-lock suite.
    request = _capture(lambda llm: llm.complete(replace(_request("x"))))  # type: ignore[attr-defined]
    assert isinstance(CapturingClient(), CapturingClient)
    assert request.user_prompt == "x"


def test_production_wiring_fixes_the_document_type() -> None:
    from app.orchestration.graph import default_documentation_service

    body = {
        "document_type": "referral_letter",
        "sections": [{"name": "summary", "text": "x", "provenance": "unknown"}],
    }
    agent = default_documentation_service(
        llm_client=FakeLlmClient(responses={PROMPT_DOCUMENTATION_DRAFT: json.dumps(body)})
    )

    assert agent.generate(_WORKFLOW_STATE)["document_type"] == "soap_note"  # type: ignore[arg-type]
