"""AUD-008: prompts to the external model carry no name or exact date of birth."""

from __future__ import annotations

from datetime import date

from app.llm.minimisation import age_in_years
from app.services.documentation_agent import build_documentation_request
from app.services.knowledge_retrieval_agent import _build_user_prompt as knowledge_prompt

STATE = {
    "workflow_id": "wf-1",
    "records_context": {
        "patient_context": {
            "id": "patient-1",
            "first_name": "Zephyrine",
            "last_name": "Quillfeather",
            "date_of_birth": "1972-05-10",
            "sex": "female",
        },
        "encounter_context": {"id": "enc-1", "reason": "Shaky and sweaty", "status": "in_progress"},
        "intake_context": {"id": "intake-1", "structured_fields": {"chief_complaint": "Shaky"}},
    },
    "knowledge_context": {"evidence_found": False, "passages": []},
}


def test_documentation_prompt_has_age_not_name_or_birth_date() -> None:
    prompt = build_documentation_request(STATE).user_prompt
    assert "Zephyrine" not in prompt and "Quillfeather" not in prompt
    assert "1972-05-10" not in prompt
    assert '"age_years":' in prompt and '"sex": "female"' in prompt
    assert "patient-1" in prompt  # internal pseudonymous id stays for source references


def test_knowledge_query_prompt_has_age_not_birth_date() -> None:
    prompt = knowledge_prompt(STATE)
    assert "1972-05-10" not in prompt and "Zephyrine" not in prompt
    assert '"age_years":' in prompt


def test_age_in_years_handles_birthdays_and_bad_input() -> None:
    assert age_in_years("1972-05-10", today=date(2026, 5, 9)) == 53
    assert age_in_years("1972-05-10", today=date(2026, 5, 10)) == 54
    assert age_in_years(date(2000, 1, 1), today=date(2026, 11, 27)) == 26
    for bad in (None, "", "not-a-date", "2999-01-01"):
        assert age_in_years(bad, today=date(2026, 11, 27)) is None
