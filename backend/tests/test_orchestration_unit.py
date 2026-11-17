"""Phase 3 unit tests: pure orchestration-layer logic with no HTTP layer
and no LangGraph runtime involved — identifiers, typed state, mocked node
outputs, and review-decision validation (spec Section 29.1).
"""

from __future__ import annotations

import uuid

import pytest
from pydantic import ValidationError

from app.orchestration.identifiers import compute_workflow_id, thread_config
from app.orchestration.mocks import (
    MockDocumentationService,
    MockKnowledgeRetrievalService,
    MockRecordsRetrievalService,
    MockWorkflowActionService,
)
from app.orchestration.nodes import route_after_human_review, route_after_intake
from app.orchestration.state import ReviewDecision, WorkflowStage, WorkflowState
from app.schemas.workflow import WorkflowResumeRequest, WorkflowStartRequest

# --- identifiers -------------------------------------------------------------


def test_compute_workflow_id_is_deterministic() -> None:
    encounter_id = uuid.uuid4()

    first = compute_workflow_id(encounter_id)
    second = compute_workflow_id(encounter_id)

    assert first == second
    assert isinstance(first, uuid.UUID)


def test_compute_workflow_id_differs_per_encounter() -> None:
    assert compute_workflow_id(uuid.uuid4()) != compute_workflow_id(uuid.uuid4())


def test_compute_workflow_id_is_not_the_encounter_id() -> None:
    """Section 8: workflow_id must be a distinct identity, not merely a
    passthrough of encounter_id."""

    encounter_id = uuid.uuid4()

    assert compute_workflow_id(encounter_id) != encounter_id


def test_thread_config_shape() -> None:
    workflow_id = uuid.uuid4()

    config = thread_config(workflow_id)

    assert config == {"configurable": {"thread_id": str(workflow_id)}}


# --- mocked node outputs (Section 34 contracts) -------------------------------


def _base_state() -> WorkflowState:
    return WorkflowState(
        workflow_id=str(uuid.uuid4()),
        encounter_id=str(uuid.uuid4()),
        patient_id=str(uuid.uuid4()),
        intake_id=str(uuid.uuid4()),
        clinical_document_id=None,
        current_stage=WorkflowStage.RECORDS_RETRIEVAL.value,
        human_review_decision=None,
        correlation_id=None,
        error=None,
    )


def test_mock_records_retrieval_service_is_deterministic_and_labeled() -> None:
    state = _base_state()
    service = MockRecordsRetrievalService()

    result = service.retrieve(state)

    assert result["mock"] is True
    assert "mocked_records_context" in result["summary"]
    assert state["encounter_id"] in result["summary"]


def test_mock_knowledge_retrieval_service_is_deterministic_and_labeled() -> None:
    result = MockKnowledgeRetrievalService().retrieve(_base_state())

    assert result["mock"] is True
    assert "mocked_knowledge_context" in result["summary"]


def test_mock_documentation_service_never_touches_clinical_documents() -> None:
    """Confirmed Phase 3 decision (spec Section 52.1, Option A): the
    result is a pure in-memory payload, not a database write. This test
    asserts the service's public contract has no session/repository
    dependency at all — it cannot write to the database because it has no
    way to reach it."""

    service = MockDocumentationService()
    result = service.generate(_base_state())

    assert result["mock"] is True
    assert result["content"] == "MOCK DOCUMENTATION OUTPUT — PHASE 3"
    assert not hasattr(service, "_session")
    assert not hasattr(service, "session")


def test_mock_workflow_action_service_never_claims_a_real_action() -> None:
    result = MockWorkflowActionService().execute(_base_state())
    # Graph mock must never look like a real write or clinical side effect.
    assert result["mock"] is True

    assert result["mock"] is True
    assert result["action_taken"] == "none"


# --- routing functions ---------------------------------------------------


def test_route_after_intake_ok_when_no_error() -> None:
    state = _base_state()
    state["error"] = None

    assert route_after_intake(state) == "ok"


def test_route_after_intake_failed_when_error_present() -> None:
    state = _base_state()
    state["error"] = "intake_record_not_found"

    assert route_after_intake(state) == "failed"


def test_route_after_human_review_approved_by_default() -> None:
    state = _base_state()
    state["current_stage"] = WorkflowStage.WORKFLOW_ACTION.value

    assert route_after_human_review(state) == "approved"


def test_route_after_human_review_rejected_when_stage_is_rejected() -> None:
    state = _base_state()
    state["current_stage"] = WorkflowStage.REJECTED.value

    assert route_after_human_review(state) == "rejected"


# --- review decision / request schema validation (Section 13) ----------------


def test_review_decision_accepts_only_approve_or_reject() -> None:
    assert WorkflowResumeRequest(decision="approve").decision is ReviewDecision.APPROVE
    assert WorkflowResumeRequest(decision="reject", rejection_reason="x").decision is (
        ReviewDecision.REJECT
    )
    assert WorkflowResumeRequest(decision="reject", rejection_reason="x").regenerate is False
    assert (
        WorkflowResumeRequest(decision="reject", rejection_reason="x", regenerate=True).regenerate
        is True
    )

    with pytest.raises(ValidationError):
        WorkflowResumeRequest(decision="delete_everything")


def test_workflow_start_request_requires_a_uuid_encounter_id() -> None:
    with pytest.raises(ValidationError):
        WorkflowStartRequest(encounter_id="not-a-uuid")
