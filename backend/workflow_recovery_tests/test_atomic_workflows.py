"""Actual PostgreSQL checkpoints, transactions, HTTP auth, locks and fault recovery.

No legacy conftest, protected database, provider, or external clinical data.
Graph agents are deterministic; all database repositories and savers are real.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import psycopg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1.endpoints.workflows import router
from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.middleware import correlation_id_middleware
from app.dependencies.db import get_db
from app.models.audit_event import AuditEvent
from app.models.document_revision import DocumentRevision
from app.models.encounter import Encounter
from app.models.enums import AuditAction, EncounterStatus, IntakeValidationStatus, UserRole
from app.models.intake_record import IntakeRecord
from app.models.patient import Patient
from app.models.user import User
from app.orchestration.graph import GraphFactory
from app.orchestration.identifiers import compute_workflow_id
from app.orchestration.mocks import MockKnowledgeRetrievalService, MockRecordsRetrievalService
from app.orchestration.runtime import GraphRuntime
from app.repositories.idempotency_key_repository import IdempotencyKeyRepository
from app.security.jwt import create_access_token
from app.services.audit_service import AuditService
from app.services.idempotency_service import compute_request_fingerprint


class Drafts:
    """Count deterministic generation calls; never create a provider client."""

    def __init__(self) -> None:
        self.calls = 0
        self.lock = threading.Lock()

    def generate(self, state):
        with self.lock:
            self.calls += 1
            call = self.calls
        return {
            "mock": False,
            "content": f"Synthetic fault-test draft {call}.",
            "document_type": "soap_note",
            "sections": [],
            "missing_information": [],
            "document_insufficient": False,
            "claimed_facts": [],
            "generation_attempt": state.get("regeneration_attempt", 0),
        }


class FaultSession(Session):
    """Inject faults immediately before or after a real PostgreSQL commit."""

    fault: str | None = None
    before_commit = None

    def commit(self) -> None:
        hook, self.before_commit = self.before_commit, None
        if hook is not None:
            hook()
        fault, self.fault = self.fault, None
        if fault == "before_commit":
            self.execute(text("SELECT 1 / 0"))
        if fault == "disconnect":
            self.execute(text("SELECT pg_terminate_backend(pg_backend_pid())"))
        super().commit()
        if fault == "after_commit":
            raise RuntimeError("Synthetic lost commit acknowledgement")


@pytest.fixture(scope="module")
def database():
    url = os.environ.get("DATABASE_URL", "")
    target = make_url(url)
    if (target.host, target.port, target.database) != ("127.0.0.1", 5558, "mediflow_mf04_faults"):
        pytest.fail("Only the dedicated MF-04 fault database is permitted")
    engine = create_engine(url)
    factory = sessionmaker(engine, class_=FaultSession, expire_on_commit=False)
    dsn = target.set(drivername="postgresql").render_as_string(hide_password=False)
    pool = ConnectionPool(
        dsn, kwargs={"autocommit": True, "row_factory": dict_row}, min_size=1, max_size=5, open=True
    )
    PostgresSaver(pool).setup()  # This fixture owns this NEW, disposable database only.
    yield factory, pool
    pool.close()
    engine.dispose()


class Harness:
    def __init__(self, factory, pool) -> None:
        self.factory = factory
        self.drafts = Drafts()
        graph_factory = GraphFactory(
            records_retrieval_service=MockRecordsRetrievalService(),
            knowledge_retrieval_service=MockKnowledgeRetrievalService(),
            documentation_service=self.drafts,
        )
        self.runtime = GraphRuntime(
            pool, graph_factory.build(checkpointer=PostgresSaver(pool)), self.drafts
        )
        with factory() as session:
            doctor = User(
                email=f"mf04-{uuid.uuid4()}@example.com",
                password_hash="unused",
                full_name="Synthetic Doctor",
                role=UserRole.DOCTOR,
            )
            session.add(doctor)
            session.flush()
            patient = Patient(
                first_name="Synthetic",
                last_name="MF04",
                date_of_birth=date(2000, 1, 1),
                sex="unspecified",
                phone_number="0000000000",
                created_by_id=doctor.id,
            )
            session.add(patient)
            session.flush()
            encounter = Encounter(
                patient_id=patient.id,
                assigned_doctor_id=doctor.id,
                created_by_id=doctor.id,
                status=EncounterStatus.IN_PROGRESS,
                reason="Synthetic PostgreSQL fault verification",
            )
            session.add(encounter)
            session.flush()
            session.add(
                IntakeRecord(
                    encounter_id=encounter.id,
                    structured_fields={},
                    validation_status=IntakeValidationStatus.COMPLETE,
                    recorded_by_id=doctor.id,
                )
            )
            session.commit()
            self.encounter_id = encounter.id
            self.doctor_id = doctor.id
        self.workflow_id = compute_workflow_id(self.encounter_id)
        token = create_access_token(
            user_id=self.doctor_id, role=UserRole.DOCTOR, settings=get_settings()
        )
        self.headers = {"Authorization": f"Bearer {token}"}
        self.fault: str | None = None
        self.before_commit = None
        app = FastAPI()
        register_exception_handlers(app)
        app.middleware("http")(correlation_id_middleware)
        app.include_router(router, prefix="/api/v1")
        app.state.graph_runtime = self.runtime

        def db():
            with factory() as session:
                session.fault, self.fault = self.fault, None
                session.before_commit, self.before_commit = self.before_commit, None
                yield session

        app.dependency_overrides[get_db] = db
        self.client = TestClient(app, raise_server_exceptions=False)

    def start(self, key: str):
        return self.client.post(
            "/api/v1/workflows",
            json={"encounter_id": str(self.encounter_id)},
            headers={**self.headers, "Idempotency-Key": key},
        )

    def resume(self, key: str, action: str, attempt: int = 0):
        payload = {
            "decision": "approve" if action == "approve" else "reject",
            "expected_regeneration_attempt": attempt,
        }
        if action != "approve":
            payload.update(
                rejection_reason="Synthetic review feedback", regenerate=action == "regenerate"
            )
        return self.client.post(
            f"/api/v1/workflows/{self.workflow_id}/resume",
            json=payload,
            headers={**self.headers, "Idempotency-Key": key},
        )

    def snapshot(self):
        # Independent connection observes committed state, never the request's own writes.
        return self.runtime.get_state(workflow_id=self.workflow_id)

    def counts(self):
        with self.factory() as session:
            revisions = list(
                session.scalars(
                    select(DocumentRevision).where(DocumentRevision.workflow_id == self.workflow_id)
                )
            )
            actions = Counter(
                session.scalars(
                    select(AuditEvent.action).where(AuditEvent.entity_id == self.workflow_id)
                )
            )
            documents = (
                session.execute(
                    text("SELECT id FROM clinical_documents WHERE encounter_id=:encounter"),
                    {"encounter": self.encounter_id},
                )
                .scalars()
                .all()
            )
            responses = session.execute(
                text(
                    "SELECT response_status_code,response_body FROM idempotency_keys "
                    "WHERE endpoint=:start OR endpoint=:resume"
                ),
                {
                    "start": "POST /api/v1/workflows",
                    "resume": f"POST /api/v1/workflows/{self.workflow_id}/resume",
                },
            ).all()
            return revisions, actions, documents, responses

    def checkpoint_counts(self):
        with self.factory() as session:
            return {
                table: session.execute(
                    text(f"SELECT count(*) FROM {table} WHERE thread_id=:workflow"),
                    {"workflow": str(self.workflow_id)},
                ).scalar_one()
                for table in ("checkpoints", "checkpoint_blobs", "checkpoint_writes")
            }


@pytest.fixture
def harness(database):
    item = Harness(*database)
    yield item
    item.client.close()


def inject(monkeypatch, action: str, fault: str) -> None:
    if fault == "checkpoint_partial":
        original = PostgresSaver.put

        def put(self, *args, **kwargs):
            result = original(self, *args, **kwargs)
            assert isinstance(self.conn, psycopg.Connection)
            self.conn.execute("SELECT 1 / 0")
            return result

        monkeypatch.setattr(PostgresSaver, "put", put)
    elif fault == "response":
        original = IdempotencyKeyRepository.store_response

        def store(self, *args, **kwargs):
            result = original(self, *args, **kwargs)
            self._session.execute(text("SELECT 1 / 0"))
            return result

        monkeypatch.setattr(IdempotencyKeyRepository, "store_response", store)
    elif fault == "audit":
        original = AuditService.record
        event = {
            "start": AuditAction.WORKFLOW_STARTED.value,
            "regenerate": AuditAction.WORKFLOW_REGENERATION_COMPLETED.value,
        }.get(action, AuditAction.WORKFLOW_HUMAN_REVIEW_DECIDED.value)

        def audit(self, **kwargs):
            original(self, **kwargs)
            if kwargs["action"] == event:
                self._session.execute(text("SELECT 1 / 0"))

        monkeypatch.setattr(AuditService, "record", audit)
    elif fault == "checkpoint":
        name = {"start": "start", "regenerate": "update_state"}.get(action, "resume")
        original = getattr(GraphRuntime, name)

        def checkpoint(self, *args, **kwargs):
            result = original(self, *args, **kwargs)
            assert self._session is not None
            self._session.execute(text("SELECT 1 / 0"))
            return result

        monkeypatch.setattr(GraphRuntime, name, checkpoint)


@pytest.mark.parametrize("action", ["start", "approve", "reject", "regenerate"])
@pytest.mark.parametrize(
    "fault",
    ["checkpoint", "checkpoint_partial", "audit", "response", "before_commit", "disconnect"],
)
def test_failure_rolls_back_all_state_and_retry_completes_once(harness, monkeypatch, action, fault):
    if action != "start":
        initial = harness.start(str(uuid.uuid4()))
        assert initial.status_code == 201, initial.text
        before = harness.snapshot()
        assert before.interrupts
    else:
        before = harness.snapshot()
    key = str(uuid.uuid4())
    before_counts = harness.checkpoint_counts()
    with monkeypatch.context() as patch:
        inject(patch, action, fault)
        if fault in {"before_commit", "disconnect"}:
            harness.fault = fault
        failed = harness.start(key) if action == "start" else harness.resume(key, action)
        assert failed.status_code == 500, failed.text
    after = harness.snapshot()
    assert after.config == before.config
    assert after.values == before.values
    assert harness.checkpoint_counts() == before_counts
    with harness.factory() as session:
        assert (
            session.execute(
                text("SELECT count(*) FROM idempotency_keys WHERE idempotency_key=:key"),
                {"key": key},
            ).scalar_one()
            == 0
        )
    revisions, actions, documents, _ = harness.counts()
    assert len(revisions) == (0 if action == "start" else 1)
    assert documents == []
    assert actions == (
        {}
        if action == "start"
        else {
            AuditAction.WORKFLOW_STARTED.value: 1,
            AuditAction.WORKFLOW_DRAFT_GENERATED.value: 1,
        }
    )
    retry = harness.start(key) if action == "start" else harness.resume(key, action)
    assert retry.status_code == (201 if action == "start" else 200), retry.text
    calls = harness.drafts.calls
    replay = harness.start(key) if action == "start" else harness.resume(key, action)
    assert replay.status_code == retry.status_code
    assert replay.json() == retry.json()
    assert harness.drafts.calls == calls
    revisions, actions, documents, _ = harness.counts()
    assert len(revisions) == (2 if action == "regenerate" else 1)
    assert len(documents) == (1 if action == "approve" else 0)
    if action == "regenerate":
        assert actions[AuditAction.WORKFLOW_REGENERATION_REQUESTED.value] == 1
        assert actions[AuditAction.WORKFLOW_REGENERATION_COMPLETED.value] == 1
        assert harness.snapshot().values["regeneration_attempt"] == 1
        assert harness.snapshot().interrupts
    elif action != "start":
        assert actions[AuditAction.WORKFLOW_HUMAN_REVIEW_DECIDED.value] == 1
        assert (
            actions[
                AuditAction.WORKFLOW_COMPLETED.value
                if action == "approve"
                else AuditAction.WORKFLOW_REJECTED.value
            ]
            == 1
        )
    assert (
        actions[AuditAction.WORKFLOW_STARTED.value]
        == actions[AuditAction.WORKFLOW_DRAFT_GENERATED.value]
        == 1
    )


@pytest.mark.parametrize("action", ["start", "approve", "reject", "regenerate"])
def test_lost_commit_acknowledgement_replays_without_generation(harness, action):
    if action != "start":
        assert harness.start(str(uuid.uuid4())).status_code == 201
    key = str(uuid.uuid4())
    harness.fault = "after_commit"
    failed = harness.start(key) if action == "start" else harness.resume(key, action)
    assert failed.status_code == 500
    calls = harness.drafts.calls
    retry = harness.start(key) if action == "start" else harness.resume(key, action)
    assert retry.status_code == (201 if action == "start" else 200), retry.text
    assert harness.drafts.calls == calls
    with harness.factory() as session:
        saved = session.execute(
            text("SELECT response_body FROM idempotency_keys WHERE idempotency_key=:key"),
            {"key": key},
        ).scalar_one()
    assert retry.json() == saved


def test_concurrent_identical_regenerations_commit_one_result(harness):
    assert harness.start(str(uuid.uuid4())).status_code == 201
    key = str(uuid.uuid4())
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: harness.resume(key, "regenerate"), range(2)))
    assert [result.status_code for result in results] == [200, 200]
    assert results[0].json() == results[1].json()
    assert harness.drafts.calls == 2  # initial draft plus ONE regeneration
    assert len(harness.counts()[0]) == 2


def test_fresh_key_cannot_apply_a_stale_review_round(harness):
    assert harness.start(str(uuid.uuid4())).status_code == 201
    assert harness.resume(str(uuid.uuid4()), "regenerate").status_code == 200
    for action in ("regenerate", "approve", "reject"):
        stale = harness.resume(str(uuid.uuid4()), action, attempt=0)
        assert stale.status_code == 409, stale.text
    assert harness.drafts.calls == 2
    approved = harness.resume(str(uuid.uuid4()), "approve", attempt=1)
    assert approved.status_code == 200, approved.text
    assert len(harness.counts()[2]) == 1


def test_concurrent_different_keys_cannot_regenerate_the_same_round_twice(harness):
    assert harness.start(str(uuid.uuid4())).status_code == 201
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(
            executor.map(lambda _: harness.resume(str(uuid.uuid4()), "regenerate"), range(2))
        )
    assert sorted(result.status_code for result in results) == [200, 409]
    assert harness.drafts.calls == 2
    assert len(harness.counts()[0]) == 2


def test_fallback_without_pipeline_does_not_commit_the_request_early(harness, monkeypatch):
    monkeypatch.setattr(psycopg.Capabilities, "has_pipeline", lambda self: False)
    with monkeypatch.context() as patch:
        inject(patch, "start", "response")
        assert harness.start(str(uuid.uuid4())).status_code == 500
    assert not harness.snapshot().values
    assert harness.checkpoint_counts() == {
        "checkpoints": 0,
        "checkpoint_blobs": 0,
        "checkpoint_writes": 0,
    }
    assert harness.counts()[0] == []


def test_new_process_recovers_document_revision_checkpoint_and_replay(harness):
    assert harness.start(str(uuid.uuid4())).status_code == 201
    key = str(uuid.uuid4())
    harness.fault = "after_commit"
    assert harness.resume(key, "regenerate").status_code == 500
    state = json.loads(
        subprocess.check_output(
            [
                sys.executable,
                "-m",
                "workflow_recovery_tests.restart_probe",
                str(harness.workflow_id),
                key,
            ],
            text=True,
        )
    )
    assert state["attempt"] == 1
    assert state["revision_count"] == 2
    assert state["replay_present"]
    key = str(uuid.uuid4())
    assert harness.resume(key, "approve", attempt=1).status_code == 200
    approved = json.loads(
        subprocess.check_output(
            [
                sys.executable,
                "-m",
                "workflow_recovery_tests.restart_probe",
                str(harness.workflow_id),
                key,
            ],
            text=True,
        )
    )
    assert approved["stage"] == "completed"
    assert approved["document_resolves"]
    assert approved["revision_link_matches"]
    assert approved["replay_present"]


def test_legacy_unversioned_payload_keeps_fingerprint_and_cached_replay(harness):
    assert harness.start(str(uuid.uuid4())).status_code == 201
    payload = {
        "decision": "reject",
        "rejection_reason": "Synthetic legacy review",
        "regenerate": True,
    }
    key = str(uuid.uuid4())
    path = f"/api/v1/workflows/{harness.workflow_id}/resume"
    headers = {**harness.headers, "Idempotency-Key": key}
    first = harness.client.post(path, json=payload, headers=headers)
    assert first.status_code == 200, first.text
    with harness.factory() as session:
        stored = session.execute(
            text("SELECT request_fingerprint FROM idempotency_keys WHERE idempotency_key=:key"),
            {"key": key},
        ).scalar_one()
    assert stored == compute_request_fingerprint(payload)
    assert harness.client.post(path, json=payload, headers=headers).json() == first.json()
    stale = harness.client.post(
        path,
        json=payload,
        headers={
            **harness.headers,
            "Idempotency-Key": str(uuid.uuid4()),
        },
    )
    assert stale.status_code == 409
    assert harness.drafts.calls == 2


def test_replay_reauthorizes_current_user(harness):
    key = str(uuid.uuid4())
    assert harness.start(key).status_code == 201
    with harness.factory() as session:
        session.get(User, harness.doctor_id).is_active = False
        session.commit()
    assert harness.start(key).status_code == 403
    assert harness.drafts.calls == 1


def test_uncommitted_checkpoints_audits_and_replay_are_invisible(harness):
    entered, release = threading.Event(), threading.Event()

    def pause():
        entered.set()
        assert release.wait(15), "Test did not release the request commit"

    harness.before_commit = pause
    key = str(uuid.uuid4())
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(harness.start, key)
        try:
            assert entered.wait(15)
            assert not harness.snapshot().values
            assert harness.counts()[0] == []
            assert harness.counts()[1] == {}
            with harness.factory() as session:
                assert (
                    session.execute(
                        text("SELECT count(*) FROM idempotency_keys WHERE idempotency_key=:key"),
                        {"key": key},
                    ).scalar_one()
                    == 0
                )
        finally:
            release.set()
        assert future.result(timeout=15).status_code == 201
    assert harness.snapshot().interrupts
    assert len(harness.counts()[0]) == 1


def test_historical_partial_approval_is_repaired_once_under_concurrent_reads(harness, monkeypatch):
    assert harness.start(str(uuid.uuid4())).status_code == 201
    with monkeypatch.context() as patch:
        # Reproduce a pre-fix checkpoint/application split in this disposable DB.
        patch.setattr(GraphRuntime, "for_session", lambda self, session: self)
        inject(patch, "approve", "response")
        assert harness.resume(str(uuid.uuid4()), "approve").status_code == 500
    assert harness.snapshot().values["human_review_decision"] == "approve"
    assert harness.counts()[2] == []
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(
            executor.map(
                lambda _: harness.client.get(
                    f"/api/v1/workflows/{harness.workflow_id}",
                    headers=harness.headers,
                ),
                range(2),
            )
        )
    assert [result.status_code for result in results] == [200, 200]
    document = results[0].json()["clinical_document_id"]
    assert document is not None
    assert results[1].json()["clinical_document_id"] == document
    revisions, _, documents, _ = harness.counts()
    assert len(documents) == 1
    assert str(revisions[0].clinical_document_id) == document
    assert harness.snapshot().values["clinical_document_id"] == document


def test_approval_persists_the_latest_reviewed_draft_and_revision_link(harness):
    assert harness.start(str(uuid.uuid4())).status_code == 201
    for attempt in range(2):
        result = harness.resume(str(uuid.uuid4()), "regenerate", attempt=attempt)
        assert result.status_code == 200, result.text
    snapshot = harness.snapshot()
    key = str(uuid.uuid4())
    approved = harness.resume(key, "approve", attempt=2)
    assert approved.status_code == 200, approved.text
    document_id = approved.json()["clinical_document_id"]
    with harness.factory() as session:
        content = session.execute(
            text("SELECT content FROM clinical_documents WHERE id=:id"), {"id": document_id}
        ).scalar_one()
        revision = session.scalars(
            select(DocumentRevision).where(
                DocumentRevision.workflow_id == harness.workflow_id,
                DocumentRevision.generation_attempt == 2,
            )
        ).one()
        assert content == revision.content == snapshot.values["documentation_context"]["content"]
        assert str(revision.clinical_document_id) == document_id
        assert str(revision.id) == snapshot.values["current_revision_id"]
    assert harness.resume(key, "approve", attempt=2).json() == approved.json()
    assert len(harness.counts()[2]) == 1


def test_regeneration_limit_refusal_commits_only_its_independent_audit(harness):
    assert harness.start(str(uuid.uuid4())).status_code == 201
    limit = get_settings().max_regeneration_attempts
    for attempt in range(limit):
        assert harness.resume(str(uuid.uuid4()), "regenerate", attempt=attempt).status_code == 200
    before = harness.snapshot()
    key = str(uuid.uuid4())
    refused = harness.resume(key, "regenerate", attempt=limit)
    assert refused.status_code == 409, refused.text
    assert refused.json()["error_code"] == "workflow_regeneration_limit_reached"
    assert harness.snapshot().config == before.config
    revisions, actions, documents, _ = harness.counts()
    assert len(revisions) == limit + 1
    assert documents == []
    assert actions[AuditAction.WORKFLOW_REGENERATION_LIMIT_REACHED.value] == 1
    assert actions[AuditAction.WORKFLOW_REGENERATION_COMPLETED.value] == limit
    with harness.factory() as session:
        assert (
            session.execute(
                text("SELECT count(*) FROM idempotency_keys WHERE idempotency_key=:key"),
                {"key": key},
            ).scalar_one()
            == 0
        )
