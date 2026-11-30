"""Phase 3 CRITICAL durability test (spec Section 29.3 — the primary
acceptance criterion for this phase).

This test proves the workflow's persisted state survives a genuine
teardown and rebuild of the LangGraph runtime — not just "the same Python
process/object is still resident in memory":

    Start workflow (real HTTP API)
        -> Intake -> REAL Records Retrieval -> Knowledge agent -> Documentation agent
        -> Human Review -> CHECKPOINT (real PostgreSQL row)
        -> ORIGINAL GraphRuntime is never reused again for this workflow
        -> A BRAND NEW GraphRuntime is constructed: a new
           psycopg_pool.ConnectionPool, a new PostgresSaver, a freshly
           compiled StateGraph — nothing in this new object graph is
           shared with the one used to start the workflow.
        -> Reading state through the new runtime recovers the exact same
           persisted values (proving PostgreSQL, not memory, is the
           source of truth).
        -> The application is pointed at the new runtime and the
           HTTP resume endpoint is called through it.
        -> Workflow Action mock runs -> END.

No sleep(), no timing assumptions, no fake in-memory state, no manually
edited checkpoint rows, and no global variables — every step uses
LangGraph's real, PostgreSQL-backed checkpoint mechanism via its public
API (``get_state`` / ``invoke`` / ``Command(resume=...)``).
"""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

import app.main as main_module
from app.core.config import get_settings
from app.models.user import User
from app.orchestration.identifiers import compute_workflow_id
from app.orchestration.runtime import GraphRuntime
from tests.conftest import auth_header
from tests.helpers import create_encounter, create_intake, create_patient


def test_process_restart_durability_survives_full_runtime_teardown_and_rebuild(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    settings = get_settings()

    # --- 1. Start the workflow through the real HTTP API. ------------------
    patient = create_patient(client, auth_header(admin_user))
    encounter = create_encounter(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        assigned_doctor_id=str(doctor_user.id),
    )
    client.patch(
        f"/api/v1/encounters/{encounter['id']}/status",
        json={"status": "in_progress"},
        headers=auth_header(doctor_user),
    )
    create_intake(client, auth_header(admin_user), encounter_id=encounter["id"])

    start_response = client.post(
        "/api/v1/workflows",
        json={"encounter_id": encounter["id"]},
        headers={**auth_header(doctor_user), "X-Correlation-ID": "restart-origin"},
    )
    assert start_response.status_code == 201, start_response.text
    workflow_id = uuid.UUID(start_response.json()["workflow_id"])
    assert start_response.json()["status"] == "waiting_for_human_review"
    assert compute_workflow_id(uuid.UUID(encounter["id"])) == workflow_id

    # --- 2. Confirm a real checkpoint exists (spec Section 29.3 point 3). --
    original_runtime: GraphRuntime = main_module.app.state.graph_runtime
    pre_restart_snapshot = original_runtime.get_state(workflow_id=workflow_id)
    correlation_id = start_response.headers["X-Correlation-ID"]
    assert pre_restart_snapshot.values["correlation_id"] == correlation_id
    assert pre_restart_snapshot.next == ("human_review",)
    # Pre-interrupt output is already durably checkpointed — including the
    # real Phase 4 records payload, which must round-trip as plain
    # serializable data (no ORM objects).
    assert pre_restart_snapshot.values["records_context"]["mock"] is False
    assert pre_restart_snapshot.values["records_context"]["source"] == "postgresql"
    assert pre_restart_snapshot.values["knowledge_context"]["mock"] is False
    assert pre_restart_snapshot.values["documentation_context"]["mock"] is False

    # --- 3. Tear down / reconstruct the graph runtime/checkpointer -------
    # context (spec Section 29.3 point 4-5): a brand-new connection pool,
    # a brand-new PostgresSaver, and a freshly compiled graph — genuinely
    # new Python objects backed only by what PostgreSQL persisted.
    rebuilt_runtime = GraphRuntime.create(settings.database_url)
    try:
        assert rebuilt_runtime is not original_runtime

        # --- 6. Resume using the same thread_id, via the new runtime. ----
        post_restart_snapshot = rebuilt_runtime.get_state(workflow_id=workflow_id)
        assert post_restart_snapshot.next == ("human_review",)
        assert post_restart_snapshot.values == pre_restart_snapshot.values
        assert post_restart_snapshot.values["correlation_id"] == correlation_id
        assert post_restart_snapshot.values["current_stage"] == "human_review"
        # Confirm previously-completed nodes are NOT rerun: the mock
        # outputs recovered from the rebuilt runtime are byte-for-byte
        # identical to what was checkpointed before the "restart", not
        # regenerated from scratch.
        assert (
            post_restart_snapshot.values["records_context"]
            == pre_restart_snapshot.values["records_context"]
        )

        # Point the running application at the rebuilt runtime and drive
        # the resume through the real HTTP API/service/authorization
        # stack — not just the bare GraphRuntime object — to prove the
        # whole application, not merely the checkpointer, recovers.
        previous_runtime = main_module.app.state.graph_runtime
        main_module.app.state.graph_runtime = rebuilt_runtime
        try:
            resume_response = client.post(
                f"/api/v1/workflows/{workflow_id}/resume",
                json={"decision": "approve"},
                headers={**auth_header(doctor_user), "X-Correlation-ID": "restart-resume"},
            )
        finally:
            main_module.app.state.graph_runtime = previous_runtime

        assert resume_response.status_code == 200, resume_response.text
        body = resume_response.json()

        # --- 7. Confirm the workflow reaches completion. ------------------
        assert body["status"] == "completed"
        assert body["current_stage"] == "completed"
        assert body["clinical_document_id"] is not None

        final_snapshot = rebuilt_runtime.get_state(workflow_id=workflow_id)
        assert final_snapshot.values["correlation_id"] == correlation_id
        assert final_snapshot.next == ()
        # AUD-037: no mock node in the production graph.
        assert final_snapshot.values["workflow_action_result"]["mock"] is False
        assert final_snapshot.values.get("clinical_document_id") == body["clinical_document_id"]
    finally:
        rebuilt_runtime.close()
