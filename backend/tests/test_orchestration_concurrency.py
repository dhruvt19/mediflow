"""Real concurrent-resume verification (spec Sections 31, 55).

Section 55 is explicit: write the test first, observe the ACTUAL behavior
against the real installed checkpointer, and only then decide whether
application-level locking is required — do not assume LangGraph's
persistence layer already serializes concurrent resumes.

WHAT WAS OBSERVED (documented here, not just asserted): a manual probe
(``runtime.resume()`` called from two threads, no service-layer lock)
against the real PostgreSQL checkpointer showed that
``langgraph-checkpoint-postgres`` provides NO mutual exclusion across two
concurrent ``graph.invoke(Command(resume=...))`` calls for the SAME
thread_id. Both calls ran the human-review -> workflow_action -> completed
path independently and both reported success, producing TWO full,
divergent post-interrupt checkpoint chains for one workflow (visible via
``get_state_history``). This is a real double-execution bug, not a
theoretical one.

The fix (``WorkflowOrchestrationService._acquire_workflow_lock``, see that
module's docstring) is a Postgres advisory lock, transaction-scoped to
each request's own session, keyed by ``workflow_id``. This test proves the
FIXED behavior: exactly one of two genuinely concurrent resume attempts
succeeds; the other is cleanly rejected with ``WorkflowNotResumableError``
(409) — never a double execution, corruption, or hang.

Uses two independent, genuinely concurrent database
transactions/connections (``raw_session_factory`` — the same pattern as
Phase 2's ``test_concurrent_finalize_and_reject_race_only_one_wins`` in
``tests/test_clinical_documents.py``), sharing the one process-scoped
``GraphRuntime`` both real requests within a process would share.
"""

from __future__ import annotations

import threading

from sqlalchemy import select

from app.core.exceptions import ConcurrentModificationError, WorkflowNotResumableError
from app.models.clinical_document import ClinicalDocument
from app.models.document_revision import DocumentRevision
from app.models.enums import EncounterStatus, UserRole
from app.orchestration.identifiers import compute_workflow_id
from app.orchestration.runtime import GraphRuntime
from app.orchestration.state import ReviewDecision
from app.schemas.workflow import WorkflowStatus
from app.services.workflow_orchestration_service import WorkflowOrchestrationService
from tests.raw_factories import make_encounter, make_intake_record, make_patient, make_user


def test_concurrent_resume_only_one_winner(
    raw_session_factory, _shared_graph_runtime: GraphRuntime
) -> None:
    setup_session = raw_session_factory()
    doctor = make_user(setup_session, role=UserRole.DOCTOR)
    patient = make_patient(setup_session, created_by_id=doctor.id)
    encounter = make_encounter(
        setup_session,
        patient_id=patient.id,
        assigned_doctor_id=doctor.id,
        created_by_id=doctor.id,
        status=EncounterStatus.IN_PROGRESS,
    )
    make_intake_record(setup_session, encounter_id=encounter.id, recorded_by_id=doctor.id)
    encounter_id = encounter.id
    doctor_id = doctor.id
    setup_session.close()

    # Start the workflow through the real service (reaches the human
    # review interrupt) before racing the resume.
    start_session = raw_session_factory()
    starter_doctor = start_session.get(type(doctor), doctor_id)
    start_service = WorkflowOrchestrationService(start_session, _shared_graph_runtime)
    started = start_service.start_workflow(encounter_id, current_user=starter_doctor)
    assert started.status == WorkflowStatus.WAITING_FOR_HUMAN_REVIEW
    workflow_id = started.workflow_id
    start_session.commit()
    start_session.close()

    assert workflow_id == compute_workflow_id(encounter_id)

    barrier = threading.Barrier(2)
    results: dict[str, object] = {}

    def _attempt(name: str) -> None:
        session = raw_session_factory()
        try:
            local_doctor = session.get(type(doctor), doctor_id)
            service = WorkflowOrchestrationService(session, _shared_graph_runtime)
            barrier.wait()  # line both threads up right before the resume call
            try:
                service.resume_workflow(
                    workflow_id,
                    decision=ReviewDecision.APPROVE,
                    rejection_reason=None,
                    current_user=local_doctor,
                )
                # The caller owns the transaction; its commit releases the lock.
                session.commit()
                results[name] = "success"
            except Exception as exc:  # noqa: BLE001 - captured for cross-thread assertion
                session.rollback()
                results[name] = exc
        finally:
            session.close()

    thread_a = threading.Thread(target=_attempt, args=("a",))
    thread_b = threading.Thread(target=_attempt, args=("b",))
    thread_a.start()
    thread_b.start()
    thread_a.join(timeout=20)
    thread_b.join(timeout=20)

    assert not thread_a.is_alive(), "resume attempt A hung — no clean rejection/serialization"
    assert not thread_b.is_alive(), "resume attempt B hung — no clean rejection/serialization"

    outcomes = list(results.values())
    successes = [outcome for outcome in outcomes if outcome == "success"]
    failures = [outcome for outcome in outcomes if not isinstance(outcome, str)]

    assert len(successes) == 1, f"expected exactly one winner, got: {results}"
    assert len(failures) == 1, f"expected exactly one loser, got: {results}"
    assert isinstance(
        failures[0], WorkflowNotResumableError
    ), f"expected the loser to be cleanly rejected as not-resumable, got: {failures[0]!r}"

    # The most important assertion: the post-interrupt path executed
    # EXACTLY ONCE, not twice — proving this is a real serialization fix,
    # not just an error message painted over a still-racing double
    # execution.
    history = list(
        _shared_graph_runtime._graph.get_state_history(
            {"configurable": {"thread_id": str(workflow_id)}}
        )
    )
    workflow_action_checkpoints = [
        snapshot
        for snapshot in history
        if snapshot.values.get("current_stage") == "workflow_action"
    ]
    completed_checkpoints = [
        snapshot for snapshot in history if snapshot.values.get("current_stage") == "completed"
    ]
    assert len(workflow_action_checkpoints) == 1, (
        "workflow_action node ran more than once for one resume — double execution, "
        f"history size={len(history)}"
    )
    assert len(completed_checkpoints) == 1, (
        "workflow reached 'completed' more than once for one resume — double execution, "
        f"history size={len(history)}"
    )

    final_snapshot = _shared_graph_runtime.get_state(workflow_id=workflow_id)
    assert final_snapshot.next == ()
    assert final_snapshot.values.get("current_stage") == "completed"
    assert final_snapshot.values.get("clinical_document_id") is not None

    verify = raw_session_factory()
    try:
        rows = list(
            verify.execute(
                select(ClinicalDocument).where(ClinicalDocument.encounter_id == encounter_id)
            ).scalars()
        )
        assert len(rows) == 1
        assert rows[0].status.value == "drafted"
    finally:
        verify.close()


def test_concurrent_regenerate_only_one_winner(
    raw_session_factory, _shared_graph_runtime: GraphRuntime
) -> None:
    setup_session = raw_session_factory()
    doctor = make_user(setup_session, role=UserRole.DOCTOR)
    patient = make_patient(setup_session, created_by_id=doctor.id)
    encounter = make_encounter(
        setup_session,
        patient_id=patient.id,
        assigned_doctor_id=doctor.id,
        created_by_id=doctor.id,
        status=EncounterStatus.IN_PROGRESS,
    )
    make_intake_record(setup_session, encounter_id=encounter.id, recorded_by_id=doctor.id)
    encounter_id = encounter.id
    doctor_id = doctor.id
    setup_session.close()

    start_session = raw_session_factory()
    starter_doctor = start_session.get(type(doctor), doctor_id)
    start_service = WorkflowOrchestrationService(start_session, _shared_graph_runtime)
    started = start_service.start_workflow(encounter_id, current_user=starter_doctor)
    assert started.status == WorkflowStatus.WAITING_FOR_HUMAN_REVIEW
    workflow_id = started.workflow_id
    start_session.commit()
    start_session.close()

    barrier = threading.Barrier(2)
    results: dict[str, object] = {}

    def _attempt(name: str) -> None:
        session = raw_session_factory()
        try:
            local_doctor = session.get(type(doctor), doctor_id)
            service = WorkflowOrchestrationService(session, _shared_graph_runtime)
            barrier.wait()
            try:
                service.resume_workflow(
                    workflow_id,
                    decision=ReviewDecision.REJECT,
                    rejection_reason="Please revise the duration.",
                    regenerate=True,
                    current_user=local_doctor,
                )
                # The caller owns the transaction; its commit releases the lock.
                session.commit()
                results[name] = "success"
            except Exception as exc:  # noqa: BLE001 - captured for cross-thread assertion
                session.rollback()
                results[name] = exc
        finally:
            session.close()

    thread_a = threading.Thread(target=_attempt, args=("a",))
    thread_b = threading.Thread(target=_attempt, args=("b",))
    thread_a.start()
    thread_b.start()
    thread_a.join(timeout=30)
    thread_b.join(timeout=30)

    assert not thread_a.is_alive()
    assert not thread_b.is_alive()

    outcomes = list(results.values())
    successes = [outcome for outcome in outcomes if outcome == "success"]
    failures = [outcome for outcome in outcomes if not isinstance(outcome, str)]
    assert len(successes) == 1, f"expected exactly one winner, got: {results}"
    assert len(failures) == 1, f"expected exactly one loser, got: {results}"
    assert isinstance(
        failures[0], ConcurrentModificationError | WorkflowNotResumableError
    ), f"expected a 409 serialization error, got: {failures[0]!r}"

    final = _shared_graph_runtime.get_state(workflow_id=workflow_id)
    assert final.interrupts

    verify = raw_session_factory()
    try:
        revisions = list(
            verify.execute(
                select(DocumentRevision).where(DocumentRevision.workflow_id == workflow_id)
            ).scalars()
        )
        documents = list(
            verify.execute(
                select(ClinicalDocument).where(ClinicalDocument.encounter_id == encounter_id)
            ).scalars()
        )
        assert len(revisions) == 2
        assert {item.generation_attempt for item in revisions} == {0, 1}
        assert documents == []
    finally:
        verify.close()
