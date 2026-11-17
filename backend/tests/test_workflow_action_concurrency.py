"""Concurrent action execution against real PostgreSQL connections."""

from __future__ import annotations

import threading
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from app.models.appointment import Appointment
from app.models.communication_draft import CommunicationDraft
from app.models.enums import AppointmentStatus, EncounterStatus, UserRole, WorkflowActionType
from app.models.patient_task import PatientTask
from app.models.user import User
from app.models.workflow_action_execution import WorkflowActionExecution
from app.orchestration.runtime import GraphRuntime
from app.orchestration.state import ReviewDecision
from app.schemas.workflow_action import (
    CreateFollowUpAppointmentRequest,
    CreatePatientTaskRequest,
    GenerateCommunicationDraftRequest,
)
from app.services.workflow_action_service import WorkflowActionService
from app.services.workflow_orchestration_service import WorkflowOrchestrationService
from tests.raw_factories import make_encounter, make_intake_record, make_patient, make_user


def _approved_workflow(
    factory, runtime: GraphRuntime, *, doctor_id: uuid.UUID, encounter_id: uuid.UUID
) -> uuid.UUID:
    start_session = factory()
    try:
        doctor = start_session.get(User, doctor_id)
        assert doctor is not None
        started = WorkflowOrchestrationService(start_session, runtime).start_workflow(
            encounter_id, current_user=doctor
        )
        workflow_id = started.workflow_id
        start_session.commit()
    finally:
        start_session.close()

    resume_session = factory()
    try:
        doctor = resume_session.get(User, doctor_id)
        assert doctor is not None
        WorkflowOrchestrationService(resume_session, runtime).resume_workflow(
            workflow_id,
            decision=ReviewDecision.APPROVE,
            rejection_reason=None,
            current_user=doctor,
        )
        resume_session.commit()
    finally:
        resume_session.close()
    return workflow_id


def test_concurrent_identical_task_creates_one_row(
    raw_session_factory, _shared_graph_runtime: GraphRuntime
) -> None:
    setup = raw_session_factory()
    doctor = make_user(setup, role=UserRole.DOCTOR)
    patient = make_patient(setup, created_by_id=doctor.id)
    encounter = make_encounter(
        setup,
        patient_id=patient.id,
        assigned_doctor_id=doctor.id,
        created_by_id=doctor.id,
        status=EncounterStatus.IN_PROGRESS,
    )
    make_intake_record(setup, encounter_id=encounter.id, recorded_by_id=doctor.id)
    doctor_id = doctor.id
    encounter_id = encounter.id
    workflow_id = _approved_workflow(
        raw_session_factory,
        _shared_graph_runtime,
        doctor_id=doctor_id,
        encounter_id=encounter_id,
    )
    setup.close()

    request = CreatePatientTaskRequest(
        action_type=WorkflowActionType.CREATE_PATIENT_TASK,
        title="Concurrent task",
        description="Only one row",
    )
    barrier = threading.Barrier(2)
    results: dict[str, object] = {}

    def _attempt(name: str) -> None:
        session = raw_session_factory()
        try:
            local_doctor = session.get(User, doctor_id)
            if local_doctor is None:  # not an assert: the except below would swallow it
                raise RuntimeError(f"user {doctor_id} not found")
            service = WorkflowActionService(session, _shared_graph_runtime)
            barrier.wait()
            execution = service.execute(workflow_id, request, current_user=local_doctor)
            session.commit()
            results[name] = execution.result_metadata.get("resource_id")
        except Exception as exc:  # noqa: BLE001 - captured for the assertion below
            session.rollback()
            results[name] = exc
        finally:
            session.close()

    threads = [threading.Thread(target=_attempt, args=(name,)) for name in ("a", "b")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)

    assert all(not thread.is_alive() for thread in threads), results
    assert results["a"] == results["b"], results
    assert isinstance(results["a"], str)

    verify = raw_session_factory()
    try:
        count = verify.execute(
            select(func.count())
            .select_from(PatientTask)
            .where(PatientTask.workflow_id == workflow_id)
        ).scalar_one()
        assert count == 1
    finally:
        verify.close()


def test_concurrent_identical_communication_draft_creates_one_row(
    raw_session_factory, _shared_graph_runtime: GraphRuntime
) -> None:
    setup = raw_session_factory()
    doctor = make_user(setup, role=UserRole.DOCTOR)
    patient = make_patient(setup, created_by_id=doctor.id)
    encounter = make_encounter(
        setup,
        patient_id=patient.id,
        assigned_doctor_id=doctor.id,
        created_by_id=doctor.id,
        status=EncounterStatus.IN_PROGRESS,
    )
    make_intake_record(setup, encounter_id=encounter.id, recorded_by_id=doctor.id)
    doctor_id = doctor.id
    encounter_id = encounter.id
    workflow_id = _approved_workflow(
        raw_session_factory,
        _shared_graph_runtime,
        doctor_id=doctor_id,
        encounter_id=encounter_id,
    )
    setup.close()

    request = GenerateCommunicationDraftRequest(
        action_type=WorkflowActionType.GENERATE_PATIENT_COMMUNICATION_DRAFT,
        communication_type="patient_message",
        subject="Visit summary",
        body="One draft only.",
    )
    barrier = threading.Barrier(2)
    results: dict[str, object] = {}

    def _attempt(name: str) -> None:
        session = raw_session_factory()
        try:
            local_doctor = session.get(User, doctor_id)
            if local_doctor is None:  # not an assert: the except below would swallow it
                raise RuntimeError(f"user {doctor_id} not found")
            service = WorkflowActionService(session, _shared_graph_runtime)
            barrier.wait()
            execution = service.execute(workflow_id, request, current_user=local_doctor)
            session.commit()
            results[name] = (
                execution.status.value,
                execution.result_metadata.get("resource_id"),
            )
        except Exception as exc:  # noqa: BLE001 - captured for the assertion below
            session.rollback()
            results[name] = exc
        finally:
            session.close()

    threads = [threading.Thread(target=_attempt, args=(name,)) for name in ("a", "b")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)

    assert all(not thread.is_alive() for thread in threads), results
    assert results["a"] == results["b"], results
    status, resource_id = results["a"]
    assert status == "succeeded"
    assert isinstance(resource_id, str)

    verify = raw_session_factory()
    try:
        drafts = verify.execute(
            select(func.count())
            .select_from(CommunicationDraft)
            .where(CommunicationDraft.workflow_id == workflow_id)
        ).scalar_one()
        executions = verify.execute(
            select(func.count())
            .select_from(WorkflowActionExecution)
            .where(WorkflowActionExecution.workflow_id == workflow_id)
        ).scalar_one()
        assert drafts == 1
        assert executions == 1
    finally:
        verify.close()


def test_concurrent_follow_ups_for_the_same_slot_only_one_books(
    raw_session_factory, _shared_graph_runtime: GraphRuntime
) -> None:
    setup = raw_session_factory()
    doctor = make_user(setup, role=UserRole.DOCTOR)
    patient_a = make_patient(setup, created_by_id=doctor.id)
    patient_b = make_patient(setup, created_by_id=doctor.id)
    encounter_a = make_encounter(
        setup,
        patient_id=patient_a.id,
        assigned_doctor_id=doctor.id,
        created_by_id=doctor.id,
        status=EncounterStatus.IN_PROGRESS,
    )
    encounter_b = make_encounter(
        setup,
        patient_id=patient_b.id,
        assigned_doctor_id=doctor.id,
        created_by_id=doctor.id,
        status=EncounterStatus.IN_PROGRESS,
    )
    make_intake_record(setup, encounter_id=encounter_a.id, recorded_by_id=doctor.id)
    make_intake_record(setup, encounter_id=encounter_b.id, recorded_by_id=doctor.id)
    doctor_id = doctor.id
    workflow_a = _approved_workflow(
        raw_session_factory,
        _shared_graph_runtime,
        doctor_id=doctor_id,
        encounter_id=encounter_a.id,
    )
    workflow_b = _approved_workflow(
        raw_session_factory,
        _shared_graph_runtime,
        doctor_id=doctor_id,
        encounter_id=encounter_b.id,
    )
    setup.close()

    start = datetime.now(UTC) + timedelta(days=12)
    end = start + timedelta(minutes=20)
    request = CreateFollowUpAppointmentRequest(
        action_type=WorkflowActionType.CREATE_FOLLOW_UP_APPOINTMENT,
        scheduled_start=start,
        scheduled_end=end,
        reason="Same slot",
    )
    barrier = threading.Barrier(2)
    results: dict[str, str] = {}

    def _attempt(name: str, workflow_id: uuid.UUID) -> None:
        session = raw_session_factory()
        try:
            local_doctor = session.get(User, doctor_id)
            if local_doctor is None:  # not an assert: the except below would swallow it
                raise RuntimeError(f"user {doctor_id} not found")
            service = WorkflowActionService(session, _shared_graph_runtime)
            barrier.wait()
            execution = service.execute(workflow_id, request, current_user=local_doctor)
            session.commit()
            results[name] = execution.status.value
        except Exception as exc:  # noqa: BLE001
            session.rollback()
            results[name] = type(exc).__name__
        finally:
            session.close()

    thread_a = threading.Thread(target=_attempt, args=("a", workflow_a))
    thread_b = threading.Thread(target=_attempt, args=("b", workflow_b))
    thread_a.start()
    thread_b.start()
    thread_a.join(timeout=20)
    thread_b.join(timeout=20)

    assert not thread_a.is_alive() and not thread_b.is_alive(), results
    assert list(results.values()).count("succeeded") == 1, results
    loser = next(value for value in results.values() if value != "succeeded")
    assert loser in {"failed", "TransactionRetryableError"}, results

    verify = raw_session_factory()
    try:
        booked = verify.execute(
            select(func.count())
            .select_from(Appointment)
            .where(
                Appointment.doctor_id == doctor_id,
                Appointment.status == AppointmentStatus.SCHEDULED,
                Appointment.scheduled_start == start,
            )
        ).scalar_one()
        assert booked == 1
    finally:
        verify.close()
