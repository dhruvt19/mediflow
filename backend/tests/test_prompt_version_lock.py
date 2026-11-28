"""AUD-023: a prompt can never change while keeping its version.

Every prompt the application sends is rendered here through the production
code path (``complete_structured`` included, so the appended output schema
counts) from fixed synthetic inputs, captured at the client boundary, and
fingerprinted. ``tests/prompt_versions.lock.json`` pins each version to its
fingerprint.

Changing a prompt therefore needs a new version string (``app/llm/prompts.py``
or ``app/services/intake_questioning.py``). Then pin it::

    PROMPT_LOCK_UPDATE=1 pytest tests/test_prompt_version_lock.py

Update mode only *adds* pins for new versions and retires versions no longer
rendered. It never rewrites an existing pin: a changed prompt under an old
version fails in every mode.
"""

from __future__ import annotations

import ast
import importlib
import json
import os
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from app.llm.prompt_fingerprint import prompt_fingerprint
from app.llm.prompts import (
    CLINICAL_PROPOSAL_VERSION,
    PRE_VISIT_EXTRACTION_VERSION,
    PRE_VISIT_SUMMARY_VERSION,
    PROMPT_DOCUMENTATION_DRAFT,
    PROMPT_DOCUMENTATION_REVISION,
    PROMPT_KNOWLEDGE_QUERY,
)
from app.llm.types import LlmRequest
from app.schemas.patient_intake import HistoryDocument
from app.schemas.pre_visit_summary import HistoryBounds
from app.services.clinical_proposal_generator import (
    ClinicalProposalGenerator,
    render_proposal_evidence,
)
from app.services.document_fact_extractor import DocumentFactExtractor
from app.services.documentation_agent import DocumentationAgent
from app.services.intake_questioning import (
    EXTRACTION_VERSION,
    PROMPT_VERSION,
    LlmAnswerInterpreter,
    QuestionPlanner,
    QuestionSelector,
)
from app.services.knowledge_retrieval_agent import KnowledgeRetrievalAgent
from app.services.pre_visit_summary_generator import (
    PreVisitSummaryGenerator,
    render_evidence_payload,
)

BACKEND = Path(__file__).resolve().parents[1]
LOCK_PATH = BACKEND / "tests" / "prompt_versions.lock.json"
UPDATE_MODE = os.environ.get("PROMPT_LOCK_UPDATE") == "1"


# --- capture at the client boundary ------------------------------------------------------


class PromptCaptured(BaseException):  # noqa: N818 - a control-flow signal, not an error
    """Raised by the capturing client; a BaseException so no handler swallows it."""

    def __init__(self, request: LlmRequest) -> None:
        super().__init__(request.prompt_version)
        self.request = request


class CapturingClient:
    """An LLM client that records the request it is given and stops the call."""

    def complete(self, request: LlmRequest) -> None:
        raise PromptCaptured(request)


def _capture(scenario: Callable[[CapturingClient], object]) -> LlmRequest:
    try:
        scenario(CapturingClient())
    except PromptCaptured as captured:
        return captured.request
    raise AssertionError("The scenario finished without calling the model.")


# --- fixed synthetic inputs (no real patient data; no dates that drift) -------------------

_PATIENT = "00000000-0000-4000-8000-000000000001"
_ENCOUNTER = "00000000-0000-4000-8000-000000000002"
_INTAKE = "00000000-0000-4000-8000-000000000003"
_CHUNK = "00000000-0000-4000-8000-000000000004"
_DOCUMENT = uuid.UUID("00000000-0000-4000-8000-000000000005")

_RECORDS: dict[str, Any] = {
    "mock": False,
    "patient_context": {
        "id": _PATIENT,
        "first_name": "Synthetic",
        "last_name": "Patient",
        # Empty on purpose: an age computed from today's date would drift.
        "date_of_birth": "",
        "sex": "female",
    },
    "encounter_context": {
        "id": _ENCOUNTER,
        "patient_id": _PATIENT,
        "assigned_doctor_id": "00000000-0000-4000-8000-000000000006",
        "status": "in_progress",
        "reason": "Fever and cough for three days",
        "created_at": "2026-01-01T09:00:00+00:00",
    },
    "intake_context": {
        "id": _INTAKE,
        "encounter_id": _ENCOUNTER,
        "structured_fields": {"chief_complaint": "Fever and cough", "allergies": "Penicillin"},
        "validation_status": "validated",
        "created_at": "2026-01-01T09:05:00+00:00",
    },
    "appointments": [],
    "source_metadata": [
        {"source_type": "intake_record", "source_id": _INTAKE, "record_type": "intake"}
    ],
}
_KNOWLEDGE: dict[str, Any] = {
    "mock": False,
    "evidence_found": True,
    "query": "adult fever and cough assessment",
    "passages": [
        {
            "chunk_id": _CHUNK,
            "document_id": "fever-protocol",
            "title": "Fever Protocol",
            "section": "Assessment",
            "version": "1.0",
            "source_reference": "fever-protocol.md#assessment",
            "text": "Record temperature and respiratory rate on arrival.",
            "final_rank": 1,
        }
    ],
}
_WORKFLOW_STATE: dict[str, Any] = {
    "workflow_id": "00000000-0000-4000-8000-000000000007",
    "encounter_id": _ENCOUNTER,
    "records_context": _RECORDS,
    "knowledge_context": _KNOWLEDGE,
}
_REVISION_STATE: dict[str, Any] = {
    **_WORKFLOW_STATE,
    "reviewer_feedback": "State the recorded allergy.",
    "regeneration_attempt": 0,
    "documentation_context": {
        "document_type": "soap_note",
        "content": "Subjective: Fever and cough.",
        "sections": [],
        "missing_information": [],
        "document_insufficient": False,
    },
}
_BOUNDS = HistoryBounds(
    encounter_limit=10,
    document_limit_per_encounter=5,
    retrieved_at=datetime(2026, 1, 1, 9, 30, tzinfo=UTC),
)


def _evidence(render: Callable[..., str]) -> str:
    return render(facts=(), conflicts=(), gaps=(), bounds=_BOUNDS, has_history=False)


#: One production call path per current prompt version.
SCENARIOS: dict[str, Callable[[CapturingClient], object]] = {
    PROMPT_KNOWLEDGE_QUERY: lambda llm: KnowledgeRetrievalAgent(llm, None).retrieve(  # type: ignore[arg-type]
        _WORKFLOW_STATE  # type: ignore[arg-type]
    ),
    PROMPT_DOCUMENTATION_DRAFT: lambda llm: DocumentationAgent(llm).generate(
        _WORKFLOW_STATE  # type: ignore[arg-type]
    ),
    PROMPT_DOCUMENTATION_REVISION: lambda llm: DocumentationAgent(llm).generate(
        _REVISION_STATE  # type: ignore[arg-type]
    ),
    EXTRACTION_VERSION: lambda llm: LlmAnswerInterpreter(llm).interpret(
        field="chief_concern", answer_text="I have had a fever and a cough since Monday."
    ),
    PROMPT_VERSION: lambda llm: QuestionSelector(QuestionPlanner(), llm_client=llm).select(
        known={}, asked=()
    ),
    PRE_VISIT_EXTRACTION_VERSION: lambda llm: DocumentFactExtractor(llm).propose(
        HistoryDocument(document_id=_DOCUMENT, content="Assessment: community-acquired cough."),
        encounter_id=uuid.UUID(_ENCOUNTER),
    ),
    PRE_VISIT_SUMMARY_VERSION: lambda llm: PreVisitSummaryGenerator(llm).generate(
        evidence_payload=_evidence(render_evidence_payload)
    ),
    CLINICAL_PROPOSAL_VERSION: lambda llm: ClinicalProposalGenerator(llm).generate(
        evidence_payload=_evidence(render_proposal_evidence)
    ),
}


# --- the lock ----------------------------------------------------------------------------


def _load_lock() -> dict[str, Any]:
    if not LOCK_PATH.exists():
        return {"pins": {}, "retired": []}
    return json.loads(LOCK_PATH.read_text(encoding="utf-8"))


def _rendered() -> dict[str, str]:
    return {version: prompt_fingerprint(_capture(run)) for version, run in SCENARIOS.items()}


@pytest.mark.parametrize("version", sorted(SCENARIOS))
def test_each_scenario_reaches_the_model_with_its_version(version: str) -> None:
    request = _capture(SCENARIOS[version])

    assert request.prompt_version == version
    assert request.system_prompt.strip()
    assert request.user_prompt.strip()


def test_every_rendered_prompt_matches_its_pinned_fingerprint() -> None:
    lock = _load_lock()
    pins: dict[str, str] = dict(lock.get("pins", {}))
    retired: list[str] = list(lock.get("retired", []))
    rendered = _rendered()

    changed = sorted(v for v, digest in rendered.items() if v in pins and pins[v] != digest)
    assert not changed, (
        f"Prompt text changed without a version bump: {changed}. Give each a new version "
        "string, then run PROMPT_LOCK_UPDATE=1 pytest tests/test_prompt_version_lock.py."
    )
    reused = sorted(set(rendered) & set(retired))
    assert not reused, f"Retired prompt versions must never be reused: {reused}"

    unpinned = sorted(set(rendered) - set(pins))
    if UPDATE_MODE:
        for version in unpinned:
            pins[version] = rendered[version]
        for version in sorted(set(pins) - set(rendered)):
            retired.append(version)
            del pins[version]
        LOCK_PATH.write_text(
            json.dumps(
                {
                    "description": (
                        "SHA-256 of every production prompt as rendered by "
                        "tests/test_prompt_version_lock.py. Pins are immutable (AUD-023)."
                    ),
                    "pins": dict(sorted(pins.items())),
                    "retired": sorted(set(retired)),
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        return
    assert not unpinned, (
        f"New prompt versions are not pinned yet: {unpinned}. "
        "Run PROMPT_LOCK_UPDATE=1 pytest tests/test_prompt_version_lock.py."
    )
    stale = sorted(set(pins) - set(rendered))
    assert not stale, f"Pinned versions no longer rendered (retire them in update mode): {stale}"


def _request_versions_in_app() -> set[str]:
    """Every ``prompt_version=`` the application passes to ``LlmRequest(...)``."""

    versions: set[str] = set()
    for path in sorted((BACKEND / "app").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        module = ".".join(path.relative_to(BACKEND).with_suffix("").parts)
        for node in ast.walk(tree):
            if not (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "LlmRequest"
            ):
                continue
            for keyword in node.keywords:
                if keyword.arg != "prompt_version":
                    continue
                value = keyword.value
                if isinstance(value, ast.Attribute) and value.attr == "prompt_version":
                    continue  # forwards an already-versioned request (e.g. a latency probe)
                assert isinstance(
                    value, ast.Name
                ), f"{module}: pass prompt_version as a named constant so it can be pinned"
                versions.add(getattr(importlib.import_module(module), value.id))
    return versions


def test_every_prompt_the_application_sends_has_a_pinned_scenario() -> None:
    sent = _request_versions_in_app()

    assert sent, "the scan found no LlmRequest construction at all"
    missing = sorted(sent - set(SCENARIOS))
    assert not missing, f"Prompts without a lock scenario: {missing}"


def test_a_one_word_prompt_edit_is_caught(monkeypatch: pytest.MonkeyPatch) -> None:
    """The guard itself: an in-place edit of a pinned prompt must not pass."""

    from app.services import documentation_agent

    pinned = _load_lock()["pins"][PROMPT_DOCUMENTATION_DRAFT]
    monkeypatch.setattr(
        documentation_agent,
        "DOCUMENTATION_DRAFT_SYSTEM_V2",
        documentation_agent.DOCUMENTATION_DRAFT_SYSTEM_V2 + " Be brief.",
    )

    edited = prompt_fingerprint(_capture(SCENARIOS[PROMPT_DOCUMENTATION_DRAFT]))

    assert edited != pinned
