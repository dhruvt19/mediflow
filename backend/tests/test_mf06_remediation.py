"""Offline regressions for the MF-06 output contract and failure boundaries."""

from __future__ import annotations

import json
import sys

import pytest

from app.core.exceptions import LlmSchemaError
from app.evaluation.live_llm import _safe_error_kind
from app.llm.fake import DEFAULT_DOCUMENTATION_DRAFT, FakeLlmClient
from app.llm.grounding import ground_documentation_draft
from app.llm.json_parse import parse_json_object
from app.llm.prompts import (
    DOCUMENTATION_DRAFT_SYSTEM,
    PROMPT_DOCUMENTATION_DRAFT_V2,
    PROMPT_DOCUMENTATION_REVISION_V2,
)
from app.llm.schemas import DocumentationDraftOutput
from app.services.documentation_agent import DocumentationAgent, build_documentation_request


@pytest.mark.parametrize("revision", [False, True])
def test_active_contract_matches_validator_and_has_no_pipe_enum(revision: bool) -> None:
    state = {"reviewer_feedback": "Preserve supported facts."} if revision else {}
    request = build_documentation_request(state)
    assert request.prompt_version == (
        PROMPT_DOCUMENTATION_REVISION_V2 if revision else PROMPT_DOCUMENTATION_DRAFT_V2
    )
    schema = json.loads(request.system_prompt.split("OUTPUT JSON SCHEMA:\n", 1)[1])
    assert schema == DocumentationDraftOutput.model_json_schema()
    assert '"provenance": "patient_record|knowledge_evidence|synthesis|unavailable"' not in (
        request.system_prompt
    )
    # Historical text remains available, rather than silently rewriting v1.
    assert "patient_record|knowledge_evidence|synthesis|unavailable" in DOCUMENTATION_DRAFT_SYSTEM
    assert "not patient evidence" in request.system_prompt


@pytest.mark.parametrize("revision", [False, True])
def test_invalid_provenance_is_retried_without_relaxing_validation(revision: bool) -> None:
    invalid = {"sections": [{"name": "subjective", "provenance": "patient_record|synthesis"}]}
    client = FakeLlmClient()
    version = PROMPT_DOCUMENTATION_REVISION_V2 if revision else PROMPT_DOCUMENTATION_DRAFT_V2
    client.queue(version, json.dumps(invalid), json.dumps(DEFAULT_DOCUMENTATION_DRAFT))
    state = {"reviewer_feedback": "Preserve supported facts."} if revision else {}
    result = DocumentationAgent(client).generate(state)
    assert len(client.calls) == 2
    assert result["prompt_version"] == version
    assert client.calls[0].system_prompt == client.calls[1].system_prompt
    assert "OUTPUT JSON SCHEMA:" in client.calls[0].system_prompt


def test_invalid_provenance_exhausts_existing_three_attempt_bound(caplog) -> None:
    caplog.set_level("INFO", logger="app.llm.structured")
    invalid = {"sections": [{"name": "subjective", "provenance": "patient_record|synthesis"}]}
    client = FakeLlmClient(responses={PROMPT_DOCUMENTATION_DRAFT_V2: json.dumps(invalid)})
    with pytest.raises(LlmSchemaError):
        DocumentationAgent(client).generate({})
    assert len(client.calls) == 3
    assert "error_types=['enum']" in caplog.text
    assert "patient_record|synthesis" not in caplog.text


def test_oversized_integer_is_a_schema_failure() -> None:
    limit = sys.get_int_max_str_digits()
    if limit == 0:
        pytest.skip("Interpreter integer conversion limit is disabled")
    with pytest.raises(LlmSchemaError):
        parse_json_object('{"value":' + "1" * (limit + 1) + "}")


def test_decoder_resource_failure_is_a_schema_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(_: str) -> dict:
        raise RecursionError("PRIVATE RESPONSE")

    monkeypatch.setattr("app.llm.json_parse.json.loads", fail)
    with pytest.raises(LlmSchemaError) as caught:
        parse_json_object('{"value": 1}')
    assert "PRIVATE" not in caught.value.message


@pytest.mark.parametrize(
    "error,expected",
    [
        (ValueError("SECRET"), "value"),
        (TypeError("SECRET"), "type"),
        (Exception("SECRET"), "other"),
    ],
)
def test_unexpected_error_diagnostic_never_contains_exception_text(error, expected) -> None:
    assert _safe_error_kind(error) == expected


def test_conflicting_real_records_cannot_be_cherry_picked_by_source_reference() -> None:
    draft = DocumentationDraftOutput.model_validate(
        {
            "sections": [
                {
                    "name": "subjective",
                    "text": "Penicillin allergy.",
                    "provenance": "patient_record",
                    "patient_source_ids": ["intake_record:i"],
                }
            ],
            "claimed_facts": [
                {"field": "allergies", "value": "penicillin", "source_id": "intake_record:i"}
            ],
        }
    )
    grounded = ground_documentation_draft(
        draft,
        records={
            "intake_context": {"id": "i", "structured_fields": {"allergies": "penicillin"}},
            "clinical_documents": [{"content": "No penicillin allergy."}],
            "source_metadata": [{"source_type": "intake_record", "source_id": "i"}],
        },
        knowledge=None,
    )
    assert grounded["claimed_facts"] == []
    assert "Penicillin allergy." not in grounded["content"]


@pytest.mark.parametrize(
    "allergies",
    ["penicillin; no known allergies", "No known allergies; penicillin", "penicillin. NKDA"],
)
def test_compound_field_denial_withholds_both_prose_and_claims(allergies: str) -> None:
    draft = DocumentationDraftOutput.model_validate(
        {
            "sections": [
                {
                    "name": "subjective",
                    "text": "Penicillin allergy.",
                    "provenance": "patient_record",
                    "patient_source_ids": ["intake_record:i"],
                }
            ],
            "claimed_facts": [
                {"field": "allergies", "value": "penicillin", "source_id": "intake_record:i"},
                {"field": "medications", "value": "metformin 500 mg"},
            ],
        }
    )
    grounded = ground_documentation_draft(
        draft,
        records={
            "intake_context": {
                "id": "i",
                "structured_fields": {"allergies": allergies, "medications": "metformin 500 mg"},
            },
            "source_metadata": [{"source_type": "intake_record", "source_id": "i"}],
        },
        knowledge=None,
    )
    assert "Penicillin allergy." not in grounded["content"]
    assert [fact["field"] for fact in grounded["claimed_facts"]] == ["medications"]


def test_trailing_separator_does_not_create_a_field_denial() -> None:
    from app.llm.fact_assertion import classify_fact
    from app.llm.patient_grounding import patient_record_evidence
    from app.llm.schemas import ClaimedFactOutput

    evidence = patient_record_evidence(
        {"intake_context": {"structured_fields": {"allergies": "penicillin;"}}}
    )
    assert classify_fact(
        ClaimedFactOutput(field="allergies", value="penicillin"), evidence
    ).is_supported
