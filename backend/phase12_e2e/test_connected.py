"""Real connected application paths; FakeLlmClient is the sole generation seam."""

from __future__ import annotations

import json
import uuid
from collections.abc import Generator
from contextlib import asynccontextmanager

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from sqlalchemy import func, select

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.llm.citation_grounding import CitationGroundingValidator
from app.llm.fake import FakeLlmClient
from app.llm.prompts import PROMPT_DOCUMENTATION_DRAFT
from app.llm.schemas import DocumentationDraftOutput
from app.main import create_app
from app.mcp.runtime import MediFlowMcpRuntime
from app.models.clinical_document import ClinicalDocument
from app.models.encounter import Encounter
from app.models.intake_record import IntakeRecord
from app.models.patient import Patient
from app.models.patient_intake_session import PatientIntakeSession
from app.models.patient_task import PatientTask
from app.models.workflow_action_execution import WorkflowActionExecution
from app.orchestration.graph import GraphFactory
from app.orchestration.identifiers import thread_config
from app.orchestration.runtime import GraphRuntime
from app.services.records_retrieval_service import RealRecordsRetrievalService
from phase12_e2e.connected_support import (
    CHUNK,
    COMPLAINT,
    FEEDBACK,
    QUERY,
    SyntheticCase,
    scripted_draft,
)
from phase12_e2e.fixtures import connected_runtime
from phase12_e2e.storage import OwnedRecords, StorageConfig

TASK = {
    "action_type": "create_patient_task",
    "title": "Synthetic clinician follow-up",
    "description": "Synthetic administrative follow-up only",
}


@pytest.fixture(scope="module")
def synthetic_case(phase12_storage: StorageConfig) -> Generator[SyntheticCase, None, None]:
    import app.dependencies.services as service_dependencies

    workflow_llm = FakeLlmClient(model_name="phase12-fake-llm")
    fake_clients = [workflow_llm]
    original_factory = service_dependencies.create_llm_client

    def observed_test_factory(settings):
        # Observe the existing external factory; do not alter intake behavior.
        client = original_factory(settings)
        assert isinstance(client, FakeLlmClient), "No live provider is permitted"
        fake_clients.append(client)
        return client

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        with connected_runtime(phase12_storage, llm_client=workflow_llm) as (runtime, rag):
            application.state.graph_runtime = runtime
            application.state.rag_runtime = rag
            application.state.mcp_runtime = MediFlowMcpRuntime.create(get_settings())
            yield

    application = create_app()
    application.router.lifespan_context = lifespan
    records = OwnedRecords.capture(SessionLocal)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(service_dependencies, "create_llm_client", observed_test_factory)
        with TestClient(application) as client:
            case = SyntheticCase(client, records, phase12_storage, workflow_llm)
            try:
                case.authenticate()
                case.create_patient()
                for branch in ("positive", "regeneration", "termination"):
                    case.encounter(branch)
                yield case
            finally:
                try:
                    case.collect_owned_children()
                    records.cleanup()
                    case.evidence["cleanup_completed"] = True
                finally:
                    case.save(fake_clients)


def subject(case: SyntheticCase, branch: str) -> dict[str, str]:
    return {
        "encounter_id": case.ids["encounters"][branch],
        "intake_id": case.ids["intakes"][branch],
    }


def assert_connected_review(case: SyntheticCase, branch: str, workflow: dict) -> dict:
    identifier = uuid.UUID(workflow["workflow_id"])
    runtime = case.client.app.state.graph_runtime
    snapshot = runtime.get_state(workflow_id=identifier)
    correlation_id = f"phase12-{case.tag}-{branch}"
    assert snapshot.values["correlation_id"] == correlation_id
    assert snapshot.next == ("human_review",)
    assert snapshot.values["workflow_id"] == str(identifier)
    records = snapshot.values["records_context"]
    assert records["mock"] is False and records["source"] == "postgresql"
    assert records["encounter_context"]["id"] == case.ids["encounters"][branch]
    assert records["patient_context"]["id"] == case.ids["patient"]
    assert records["intake_context"]["id"] == case.ids["intakes"][branch]
    assert records["intake_context"]["structured_fields"]["chief_complaint"] == COMPLAINT
    assert records["clinical_documents"] == []
    knowledge = snapshot.values["knowledge_context"]
    assert knowledge["mock"] is False and knowledge["source"] == "hybrid_rag"
    assert knowledge["evidence_found"] is True and knowledge["query"] == QUERY
    passages = knowledge["passages"]
    expected = next(p for p in passages if p["chunk_id"] == CHUNK)
    assert expected["document_id"] == "contact-isolation-sop"
    assert expected["version"] == "1.0" and expected["source_reference"]
    assert any(p["semantic_rank"] is not None for p in passages)
    assert any(p["lexical_rank"] is not None for p in passages)
    assert all(p["fusion_score"] > 0 and p["rerank_score"] is not None for p in passages)
    documentation = snapshot.values["documentation_context"]
    assert documentation["mock"] is False and documentation["llm_model"] == "phase12-fake-llm"
    assert documentation["generation_attempt"] == 0
    names = {s["name"] for s in documentation["sections"]}
    assert names - {"relevant_protocols"} == {"subjective", "objective", "assessment", "plan"}
    # AUD-002: any system-built protocol reference cites only chunks actually retrieved.
    retrieved = {p["chunk_id"] for p in passages}
    for section in documentation["sections"]:
        if section["name"] == "relevant_protocols":
            assert section["citation_ids"] and set(section["citation_ids"]) <= retrieved
            assert section["provenance"] == "knowledge_evidence"
    raw = DocumentationDraftOutput.model_validate_json(scripted_draft(case.ids["intakes"][branch]))
    raw_objective = next(section for section in raw.sections if section.name == "objective")
    grounding = CitationGroundingValidator(knowledge).evaluate(raw_objective)
    assert grounding.citations[0].valid and not grounding.claim_supported
    objective = next(
        section for section in documentation["sections"] if section["name"] == "objective"
    )
    assert objective["citation_ids"] == []
    assert objective["provenance"] == "insufficient_evidence"
    assert raw_objective.text not in documentation["content"]
    assert documentation["document_insufficient"] is True
    subjective = next(s for s in documentation["sections"] if s["name"] == "subjective")
    assert subjective["patient_source_ids"] == [case.ids["intakes"][branch]]
    assert subjective["provenance"] == "patient_record"
    assert COMPLAINT in subjective["text"]
    # The actual documentation request consumed the graph's retrieved evidence.
    call = next(
        c
        for c in case.llm.calls
        if c.workflow_id == str(identifier) and c.prompt_version == PROMPT_DOCUMENTATION_DRAFT
    )
    assert CHUNK in call.user_prompt and case.ids["intakes"][branch] in call.user_prompt
    with PostgresSaver.from_conn_string(case.storage.dsn) as reader:
        restored = reader.get_tuple(thread_config(identifier))
        assert restored is not None
        assert restored.checkpoint["channel_values"]["knowledge_context"] == knowledge
        assert restored.checkpoint["channel_values"]["documentation_context"] == documentation
        assert restored.checkpoint["channel_values"]["correlation_id"] == correlation_id
        assert restored.config["configurable"]["thread_id"] == str(identifier)
    case.evidence.setdefault("workflows", {})[branch] = {
        "workflow_id": str(identifier),
        "checkpoint_id": restored.config["configurable"]["checkpoint_id"],
        "independent_session_recovered": True,
        "workflow_correlation_id": snapshot.values.get("correlation_id"),
        "passages": [
            {
                key: p.get(key)
                for key in (
                    "chunk_id",
                    "document_id",
                    "version",
                    "source_reference",
                    "semantic_rank",
                    "lexical_rank",
                    "fusion_score",
                    "rerank_score",
                    "final_rank",
                )
            }
            for p in passages
        ],
        "documentation_consumed_records_and_knowledge": True,
    }
    return snapshot.values


def _is_access_audit(action: str) -> bool:
    """Read, listing, download and denial events added by AUD-007."""
    return action == "access.permission_denied" or action.endswith(
        (".viewed", "_viewed", "_listed", ".access_denied", ".downloaded")
    )


def assert_audit(case: SyntheticCase, branch: str, expected: set[str]) -> None:
    workflow_id = case.ids["workflows"][branch]
    encounter_id = case.ids["encounters"][branch]
    entities = {
        workflow_id,
        encounter_id,
        case.ids["intakes"][branch],
        case.ids["patient"],
        case.ids["interview"],
    }
    for category in ("documents", "actions", "tasks"):
        identifier = case.ids.get(category, {}).get(branch)
        if identifier:
            entities.add(identifier)
    rows = [row for row in case.audit_rows() if str(row.entity_id) in entities]
    assert expected <= {row.action for row in rows}
    forbidden = {
        "password",
        "password_hash",
        "token",
        "access_token",
        "authorization",
        "secret",
        "content",
        "structured_fields",
        "answer_text",
        "chief_complaint",
        "description",
    }
    case_users = {uuid.UUID(user["id"]) for user in case.users.values()}
    for row in rows:
        assert row.created_at is not None and row.actor_id is not None
        if _is_access_audit(row.action):
            # AUD-007 read/denial events belong to whoever looked or was refused.
            assert row.actor_id in case_users
        else:
            expected_actor = (
                "admin"
                if row.entity_type in {"patient", "patient_intake_session", "intake_record"}
                or row.action == "encounter.created"
                else "doctor"
            )
            assert row.actor_id == uuid.UUID(case.users[expected_actor]["id"])
        assert not (forbidden & {key.lower() for key in row.event_metadata})
        serialized = json.dumps(row.event_metadata)
        assert COMPLAINT not in serialized and TASK["description"] not in serialized
        assert all(token not in serialized for token in case.tokens.values())
        if (
            row.entity_type == "workflow"
            and str(row.entity_id) == workflow_id
            and not _is_access_audit(row.action)
        ):
            assert row.actor_id == uuid.UUID(case.users["doctor"]["id"])
            assert row.event_metadata["encounter_id"] == encounter_id
            assert row.event_metadata["correlation_id"] == f"phase12-{case.tag}-{branch}"
        if row.action == "patient.created":
            assert row.event_metadata == {}
    workflow_events = [row for row in rows if str(row.entity_id) == workflow_id]
    case.evidence.setdefault("audit", {})[branch] = {
        "actions": sorted({row.action for row in rows}),
        "workflow_audit_correlation_present": any(
            "correlation_id" in row.event_metadata for row in workflow_events
        ),
        "raw_clinical_narrative_or_secrets_found": False,
        "patient_identity_metadata_present": any("last_name" in row.event_metadata for row in rows),
    }


def test_connected_positive_workflow_and_authorization(synthetic_case: SyntheticCase) -> None:
    case = synthetic_case
    owner = subject(case, "positive")
    encounter_id = owner["encounter_id"]
    case.reject("GET", f"/api/v1/encounters/{encounter_id}", status=404, code="encounter_not_found")
    assert (
        case.request("GET", f"/api/v1/encounters/{encounter_id}")["patient_id"]
        == case.ids["patient"]
    )
    with SessionLocal() as session:
        assert session.get(Patient, uuid.UUID(case.ids["patient"])) is not None
        encounter = session.get(Encounter, uuid.UUID(encounter_id))
        assert encounter.assigned_doctor_id == uuid.UUID(case.users["doctor"]["id"])
        intake = session.get(IntakeRecord, uuid.UUID(owner["intake_id"]))
        assert intake.encounter_id == encounter.id and intake.recorded_by_id == uuid.UUID(
            case.users["admin"]["id"]
        )
        interview = session.get(PatientIntakeSession, uuid.UUID(case.ids["interview"]))
        assert interview.status.value == "completed" and interview.created_by_id == uuid.UUID(
            case.users["admin"]["id"]
        )
    case.reject(
        "GET",
        f"/api/v1/encounters/{case.ids['encounters']['regeneration']}/intake-records/{owner['intake_id']}",
        actor="doctor",
        status=404,
        code="intake_record_not_found",
    )
    workflow = case.start("positive", owner)
    workflow_id = workflow["workflow_id"]
    values = assert_connected_review(case, "positive", workflow)
    case.reject("GET", f"/api/v1/workflows/{workflow_id}", status=404, code="encounter_not_found")
    case.reject(
        "POST",
        f"/api/v1/workflows/{workflow_id}/resume",
        payload={"decision": "approve"},
        status=404,
        code="encounter_not_found",
    )
    case.reject(
        "POST",
        f"/api/v1/workflows/{workflow_id}/resume",
        actor="admin",
        payload={"decision": "approve"},
        status=403,
        code="workflow_approve_not_allowed",
    )
    case.reject(
        "POST",
        f"/api/v1/workflows/{workflow_id}/actions",
        actor="doctor",
        payload=TASK,
        status=409,
        code="workflow_action_approval_required",
    )
    case.reject(
        "POST",
        f"/api/v1/clinical-documents/{workflow['current_revision_id']}/finalize",
        actor="doctor",
        payload={"version": 1},
        status=404,
        code="clinical_document_not_found",
    )
    case.reject(
        "POST",
        "/api/v1/workflows",
        actor="doctor",
        payload={"encounter_id": encounter_id},
        status=409,
        code="workflow_already_exists",
    )
    final = case.approve_and_finalize("positive", workflow_id)
    assert final["encounter_id"] == encounter_id
    retrieved = RealRecordsRetrievalService().retrieve(values)
    assert [d["id"] for d in retrieved["clinical_documents"]] == [final["id"]]
    assert all(d["status"] == "finalized" for d in retrieved["clinical_documents"])
    case.reject(
        "POST",
        f"/api/v1/workflows/{workflow_id}/resume",
        actor="doctor",
        payload={"decision": "approve"},
        status=409,
        code="workflow_not_resumable",
    )
    key = f"phase12-task-{case.tag}"
    action = case.request(
        "POST", f"/api/v1/workflows/{workflow_id}/actions", payload=TASK, key=key, branch="positive"
    )
    assert action["status"] == "succeeded" and action["resource_type"] == "patient_task"
    assert action["workflow_id"] == workflow_id and action["encounter_id"] == encounter_id
    assert action["patient_id"] == case.ids["patient"]
    case.records.track("workflow_action_executions", action["id"])
    case.records.track("patient_tasks", action["resource_id"])
    case.ids["actions"] = {"positive": action["id"]}
    case.ids["tasks"] = {"positive": action["resource_id"]}
    audit_count = len(case.audit_rows())
    replay = case.request(
        "POST", f"/api/v1/workflows/{workflow_id}/actions", payload=TASK, key=key, branch="positive"
    )
    assert replay == action and len(case.audit_rows()) == audit_count
    case.reject(
        "POST",
        f"/api/v1/workflows/{workflow_id}/actions",
        actor="doctor",
        key=key,
        payload={**TASK, "title": "Changed synthetic task"},
        status=409,
        code="idempotency_key_reused",
    )
    with SessionLocal() as session:
        assert (
            session.scalar(
                select(func.count())
                .select_from(WorkflowActionExecution)
                .where(WorkflowActionExecution.workflow_id == uuid.UUID(workflow_id))
            )
            == 1
        )
        assert (
            session.scalar(
                select(func.count())
                .select_from(PatientTask)
                .where(PatientTask.encounter_id == uuid.UUID(encounter_id))
            )
            == 1
        )
        task = session.get(PatientTask, uuid.UUID(action["resource_id"]))
        assert task.title == TASK["title"] and task.description == TASK["description"]
        execution = session.get(WorkflowActionExecution, uuid.UUID(action["id"]))
        assert execution.input_metadata["correlation_id"] == f"phase12-{case.tag}-positive"
        assert execution.created_by_id == uuid.UUID(case.users["doctor"]["id"])
        assert execution.completed_at is not None and execution.result_metadata
        case.evidence["action_correlation"] = {
            "input_metadata_keys": sorted(execution.input_metadata),
            "result_metadata_keys": sorted(execution.result_metadata),
            "persisted_correlation_id": execution.input_metadata.get("correlation_id")
            or execution.result_metadata.get("correlation_id"),
        }
    case.evidence["idempotency"] = {
        "same_key_same_payload_replayed": True,
        "changed_payload_rejected": True,
        "executions": 1,
        "tasks": 1,
        "replay_added_audit": False,
    }
    assert_audit(
        case,
        "positive",
        {
            "patient.created",
            "intake_session.completed",
            "intake_record.created",
            "workflow.started",
            "workflow.draft_generated",
            "workflow.human_review_decided",
            "workflow.completed",
            "clinical_document.created",
            "clinical_document.finalized",
            "workflow.action_requested",
            "workflow.action_started",
            "workflow.action_succeeded",
        },
    )


def test_connected_bounded_regeneration_and_approved_revision(
    synthetic_case: SyntheticCase,
) -> None:
    case = synthetic_case
    workflow = case.start("regeneration", subject(case, "regeneration"))
    workflow_id = workflow["workflow_id"]
    assert_connected_review(case, "regeneration", workflow)
    initial = case.revisions(workflow_id)[0]
    previous = initial
    for attempt in (1, 2):
        result = case.request(
            "POST",
            f"/api/v1/workflows/{workflow_id}/resume",
            branch="regeneration",
            payload={
                "decision": "reject",
                "rejection_reason": FEEDBACK,
                "regenerate": True,
                "expected_regeneration_attempt": attempt - 1,
            },
        )
        assert (
            result["status"] == "waiting_for_human_review"
            and result["regeneration_attempt"] == attempt
        )
        revisions = case.revisions(workflow_id)
        current = revisions[0]
        assert len(revisions) == attempt + 1 and current["generation_attempt"] == attempt
        assert current["source_revision_id"] == previous["id"]
        assert (
            current["reviewer_feedback"] == FEEDBACK
            and current["reviewer_id"] == case.users["doctor"]["id"]
        )
        assert (
            next(r for r in revisions if r["id"] == initial["id"])["content"] == initial["content"]
        )
        assert current["content"] != previous["content"]
        previous = current
    calls_before = len(case.llm.calls)
    case.reject(
        "POST",
        f"/api/v1/workflows/{workflow_id}/resume",
        actor="doctor",
        status=409,
        code="workflow_regeneration_limit_reached",
        allow_limit_audit=True,
        payload={
            "decision": "reject",
            "rejection_reason": FEEDBACK,
            "regenerate": True,
            "expected_regeneration_attempt": 2,
        },
    )
    assert len(case.llm.calls) == calls_before and len(case.revisions(workflow_id)) == 3
    final = case.approve_and_finalize("regeneration", workflow_id)
    assert final["content"] == previous["content"] and final["content"] != initial["content"]
    case.evidence["regeneration"] = {
        "attempts": [0, 1, 2],
        "feedback_preserved": True,
        "lineage_preserved": True,
        "third_attempt_rejected": True,
        "finalized_approved_generation": 2,
    }
    assert_audit(
        case,
        "regeneration",
        {
            "workflow.regeneration_requested",
            "workflow.regeneration_completed",
            "workflow.regeneration_limit_reached",
            "workflow.human_review_decided",
            "clinical_document.finalized",
        },
    )


def test_connected_terminal_rejection_prevents_side_effects(synthetic_case: SyntheticCase) -> None:
    case = synthetic_case
    workflow = case.start("termination", subject(case, "termination"))
    workflow_id = workflow["workflow_id"]
    assert_connected_review(case, "termination", workflow)
    result = case.request(
        "POST",
        f"/api/v1/workflows/{workflow_id}/resume",
        branch="termination",
        payload={"decision": "reject", "rejection_reason": FEEDBACK, "regenerate": False},
    )
    assert result["status"] == "rejected" and result["clinical_document_id"] is None
    state = case.client.app.state.graph_runtime.get_state(workflow_id=uuid.UUID(workflow_id))
    assert state.next == () and state.values["current_stage"] == "rejected"
    case.reject(
        "POST",
        f"/api/v1/workflows/{workflow_id}/resume",
        actor="doctor",
        status=409,
        code="workflow_not_resumable",
        payload={"decision": "approve"},
    )
    case.reject(
        "POST",
        f"/api/v1/workflows/{workflow_id}/actions",
        actor="doctor",
        payload=TASK,
        status=409,
        code="workflow_action_approval_required",
    )
    case.reject(
        "POST",
        f"/api/v1/clinical-documents/{workflow['current_revision_id']}/finalize",
        actor="doctor",
        payload={"version": 1},
        status=404,
        code="clinical_document_not_found",
    )
    with SessionLocal() as session:
        encounter_id = uuid.UUID(case.ids["encounters"]["termination"])
        for model in (ClinicalDocument, PatientTask, WorkflowActionExecution):
            assert (
                session.scalar(
                    select(func.count())
                    .select_from(model)
                    .where(model.encounter_id == encounter_id)
                )
                == 0
            )
    case.evidence["termination"] = {
        "status": "rejected",
        "documents": 0,
        "tasks": 0,
        "executions": 0,
        "resume_rejected": True,
        "action_rejected": True,
        "finalization_rejected": True,
    }
    assert_audit(case, "termination", {"workflow.human_review_decided", "workflow.rejected"})


def test_connected_correlation_survives_runtime_rebuild_and_later_actions(
    synthetic_case: SyntheticCase,
) -> None:
    case = synthetic_case
    case.encounter("restart")
    workflow = case.start("restart", subject(case, "restart"))
    workflow_id = uuid.UUID(workflow["workflow_id"])
    correlation = f"phase12-{case.tag}-restart"
    original = case.client.app.state.graph_runtime
    checkpoint = original.get_state(workflow_id=workflow_id)
    assert checkpoint.values["correlation_id"] == correlation
    # A new pool, saver, graph, and runtime must recover from PostgreSQL only.
    # No setup(), manual checkpoint writes, or process-local correlation context.
    with ConnectionPool(
        conninfo=case.storage.dsn,
        kwargs={"autocommit": True, "row_factory": dict_row},
        min_size=1,
        max_size=2,
    ) as pool:
        saver = PostgresSaver(pool)
        factory = GraphFactory(llm_client=case.llm)
        rebuilt = GraphRuntime(
            pool, factory.build(checkpointer=saver), factory.documentation_service
        )
        restored = rebuilt.get_state(workflow_id=workflow_id)
        assert rebuilt is not original and restored.values == checkpoint.values
        assert restored.config["configurable"]["thread_id"] == str(workflow_id)
        case.client.app.state.graph_runtime = rebuilt
        try:
            approved = case.request(
                "POST",
                f"/api/v1/workflows/{workflow_id}/resume",
                branch="resume-after-restart",
                payload={"decision": "approve"},
            )
            assert approved["status"] == "completed"
            case.records.track("clinical_documents", approved["clinical_document_id"])
            assert (
                rebuilt.get_state(workflow_id=workflow_id).values["correlation_id"] == correlation
            )
            executions = []
            for title in ("Synthetic restart action one", "Synthetic restart action two"):
                action = case.request(
                    "POST",
                    f"/api/v1/workflows/{workflow_id}/actions",
                    branch="action-after-restart",
                    payload={**TASK, "title": title},
                )
                assert action["status"] == "succeeded"
                executions.append(action["id"])
                case.records.track("workflow_action_executions", action["id"])
                case.records.track("patient_tasks", action["resource_id"])
                with SessionLocal() as session:
                    execution = session.get(WorkflowActionExecution, uuid.UUID(action["id"]))
                    assert execution.input_metadata["correlation_id"] == correlation
            assert len(set(executions)) == 2
        finally:
            case.client.app.state.graph_runtime = original
    rows = [r for r in case.audit_rows() if r.entity_id == workflow_id]
    assert {"workflow.started", "workflow.completed", "workflow.action_succeeded"} <= {
        r.action for r in rows
    }
    assert all(r.event_metadata["correlation_id"] == correlation for r in rows)
    origins = [
        original.get_state(workflow_id=uuid.UUID(identifier)).values["correlation_id"]
        for identifier in case.ids["workflows"].values()
    ]
    assert len(origins) == len(set(origins))
    case.evidence["durable_correlation"] = {
        "correlation_id": correlation,
        "fresh_runtime_and_session": True,
        "cross_request_resume_preserved": True,
        "multiple_action_execution_ids": executions,
        "workflow_audits_preserved": True,
        "multiple_workflows_isolated": True,
    }
