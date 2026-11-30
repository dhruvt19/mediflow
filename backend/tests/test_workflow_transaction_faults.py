"""MF-04 backend: workflow transaction-boundary fault injection.

Drives the real production call path

    POST /api/v1/workflows[/{id}/resume]
      -> run_idempotent -> IdempotencyService.run
      -> WorkflowOrchestrationService.start_workflow / resume_workflow

with these replacements only:

* ``Session`` - a transactional fake. Writes are pending until ``commit()``;
  ``rollback()`` and ``close()`` discard them (SQLAlchemy's documented
  unit-of-work semantics; ``get_db`` only closes the session).
* Repositories and collaborator services that would issue SQL write to that
  fake session. The independent limit-audit transaction uses the real
  ``AuditService`` on its own fake session.
* ``GraphRuntime`` - a session-bound transactional checkpoint double. No graph,
  model or provider runs. Real saver behavior has separate PostgreSQL tests.

These tests assert request ownership, rollback and replay contracts. They do
not establish PostgreSQL locking, visibility or durability; the isolated suite
in ``workflow_recovery_tests`` exercises those with real SQL and checkpoints.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Generator
from copy import copy, deepcopy
from types import SimpleNamespace

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from app.api.v1.endpoints import workflows
from app.core.exception_handlers import register_exception_handlers
from app.core.exceptions import ClinicalDocumentNotFoundError
from app.core.middleware import correlation_id_middleware
from app.dependencies.db import get_db
from app.dependencies.orchestration import get_workflow_orchestration_service
from app.dependencies.rbac import require_any_role
from app.dependencies.services import get_idempotency_service
from app.models.audit_event import AuditEvent
from app.models.enums import AuditAction, EncounterStatus, UserRole
from app.orchestration.identifiers import compute_workflow_id
from app.services.idempotency_service import IdempotencyService
from app.services.regeneration_policy import RegenerationPolicy
from app.services.workflow_orchestration_service import WorkflowOrchestrationService

START = "POST /api/v1/workflows"


class InjectedFault(RuntimeError):
    """A synthetic failure standing in for a crash or a lost connection."""


# --- transactional fakes ------------------------------------------------------


class FakeDatabase:
    def __init__(self) -> None:
        self.committed: dict[str, dict] = defaultdict(dict)


class FakeSession:
    def __init__(self, database: FakeDatabase, *, fail_commit: bool = False) -> None:
        self._db = database
        self._pending: dict[str, dict] = defaultdict(dict)
        self._open = False
        self._fail_commit = fail_commit
        self.events: list[str] = []

    def put(self, table: str, key: object, record: object) -> None:
        self._open = True
        self._pending[table][key] = record

    def get(self, table: str, key: object) -> object | None:
        if key in self._pending[table]:
            return self._pending[table][key]
        return self._db.committed[table].get(key)

    def rows(self, table: str) -> list:
        return list({**self._db.committed[table], **self._pending[table]}.values())

    def add(self, obj: object) -> None:
        if not isinstance(obj, AuditEvent):
            raise AssertionError(f"unexpected ORM write: {type(obj).__name__}")
        self.put("audit", uuid.uuid4(), obj)

    def flush(self) -> None:
        pass

    def execute(self, statement: object, params: object = None) -> None:
        self._open = True
        self.events.append("advisory_lock")

    def commit(self) -> None:
        if self._fail_commit:
            raise InjectedFault("commit failed")
        for table, rows in self._pending.items():
            self._db.committed[table].update(rows)
        self._pending = defaultdict(dict)
        self._open = False
        self.events.append("commit")

    def rollback(self) -> None:
        self._pending = defaultdict(dict)
        self._open = False
        self.events.append("rollback")

    def close(self) -> None:
        if self._open:
            self.rollback()


class Faults:
    def __init__(self) -> None:
        self.fail_store_response = False
        self.fail_create_document = False
        self.fail_independent_audit_commit = False
        self.fail_audit_actions: set[str] = set()


class FakeIdempotencyRepository:
    def __init__(self, session: FakeSession, faults: Faults) -> None:
        self._session = session
        self._faults = faults

    def get(self, *, idempotency_key: str, endpoint: str, caller_id=None):
        return self._session.get("idempotency", (idempotency_key, endpoint, caller_id))

    def delete_expired_key(self, **_kwargs) -> int:
        """Retention is not part of the transaction-fault scenarios."""
        return 0

    def create_placeholder(
        self, *, idempotency_key: str, endpoint: str, request_fingerprint: str, caller_id=None
    ):
        if self.get(idempotency_key=idempotency_key, endpoint=endpoint, caller_id=caller_id):
            raise IntegrityError("INSERT INTO idempotency_keys", {}, Exception("duplicate key"))
        record = SimpleNamespace(
            key=(idempotency_key, endpoint, caller_id),
            request_fingerprint=request_fingerprint,
            response_status_code=None,
            response_body=None,
        )
        self._session.put("idempotency", record.key, record)
        return record

    def store_response(self, record, *, status_code: int, body: dict):
        if self._faults.fail_store_response:
            raise InjectedFault("process lost before the idempotent response was stored")
        stored = copy(record)
        stored.response_status_code = status_code
        stored.response_body = body
        self._session.put("idempotency", record.key, stored)
        return stored


class FakeAudit:
    def __init__(self, session: FakeSession, faults: Faults) -> None:
        self._session = session
        self._faults = faults

    def record(self, **event) -> None:
        if event["action"] in self._faults.fail_audit_actions:
            raise InjectedFault(f"failure after the checkpoint write ({event['action']})")
        self._session.put("audit", uuid.uuid4(), SimpleNamespace(**event))


class FakeRevisions:
    def __init__(self, session: FakeSession) -> None:
        self._session = session

    def _for(self, workflow_id: uuid.UUID) -> list:
        rows = [r for r in self._session.rows("revision") if r.workflow_id == workflow_id]
        return sorted(rows, key=lambda r: r.version_number)

    def latest_for_workflow(self, workflow_id: uuid.UUID):
        rows = self._for(workflow_id)
        return rows[-1] if rows else None

    def persist_generated_draft(self, *, workflow_id, encounter_id, generation_attempt, draft, **_):
        record = SimpleNamespace(
            id=uuid.uuid4(),
            workflow_id=workflow_id,
            encounter_id=encounter_id,
            version_number=len(self._for(workflow_id)) + 1,
            generation_attempt=generation_attempt,
            content=draft["content"],
            structured_payload={"document_type": "soap_note"},
            prompt_version=None,
            llm_model=None,
            llm_provider=None,  # mirrors DocumentRevision (AUD-051 provenance columns)
            prompt_sha256=None,
            clinical_document_id=None,
        )
        self._session.put("revision", record.id, record)
        return record

    def link_clinical_document(self, revision, document_id: uuid.UUID) -> None:
        linked = copy(revision)
        linked.clinical_document_id = document_id
        self._session.put("revision", revision.id, linked)


class FakeReviewDecisions:
    """Review decisions (AUD-050) recorded in the fake transaction."""

    def __init__(self, session: FakeSession) -> None:
        self._session = session

    def record(self, **fields):
        row = SimpleNamespace(id=uuid.uuid4(), **fields)
        self._session.put("review_decision", row.id, row)
        return row


class FakeDocuments:
    def __init__(self, session: FakeSession, faults: Faults) -> None:
        self._session = session
        self._faults = faults

    def create_document(self, encounter_id, payload, *, current_user, correlation_id=None):
        if self._faults.fail_create_document:
            raise InjectedFault("document insert failed")
        record = SimpleNamespace(
            id=uuid.uuid4(), encounter_id=encounter_id, content=payload.content
        )
        self._session.put("document", record.id, record)
        return record

    def get_document(self, document_id, *, current_user):
        record = self._session.get("document", document_id)
        if record is None:
            raise ClinicalDocumentNotFoundError()
        return record


def _draft(attempt: int) -> dict:
    return {
        "mock": False,
        "content": f"Synthetic SOAP draft {attempt}.",
        "document_type": "soap_note",
    }


class FakeRuntime:
    """Transactional checkpoint double; PostgreSQL authority is tested separately."""

    def __init__(self, database: FakeDatabase, session=None, root=None) -> None:
        self.database = database
        self.session = session
        self.root = root or self
        self._generations = 0

    @property
    def checkpoints(self):
        return self.database.committed["checkpoint"]

    @property
    def generations(self):
        return self.root._generations

    def for_session(self, session):
        return FakeRuntime(self.database, session=session, root=self.root)

    def prepare_generation(self, state):
        """AUD-026 seam: this fake generates inside ``start`` (counted there)."""
        return {}

    def _get(self, workflow_id):
        return deepcopy(
            self.session.get("checkpoint", workflow_id)
            if self.session
            else self.checkpoints.get(workflow_id)
        )

    def _put(self, workflow_id, checkpoint):
        assert self.session is not None
        self.session.put("checkpoint", workflow_id, checkpoint)

    def get_state(self, *, workflow_id: uuid.UUID):
        checkpoint = self._get(workflow_id)
        if checkpoint is None:
            return SimpleNamespace(values={}, interrupts=(), next=(), created_at=None)
        return SimpleNamespace(
            values=dict(checkpoint["values"]),
            interrupts=tuple(SimpleNamespace(value=dict(i)) for i in checkpoint["interrupts"]),
            next=tuple(checkpoint["next"]),
            created_at=None,
        )

    def start(self, initial_state, *, workflow_id: uuid.UUID) -> dict:
        self.root._generations += 1
        values = {
            **initial_state,
            "current_stage": "human_review",
            "documentation_context": _draft(0),
        }
        self._put(
            workflow_id,
            {
                "values": values,
                "interrupts": [
                    {
                        "type": "human_review_required",
                        "workflow_id": str(workflow_id),
                        "encounter_id": initial_state["encounter_id"],
                        "clinical_document_id": None,
                        "message": "Review the generated draft.",
                    }
                ],
                "next": ["human_review"],
            },
        )
        return values

    def resume(self, resume_value: str, *, workflow_id: uuid.UUID) -> dict:
        checkpoint = self._get(workflow_id)
        checkpoint["values"]["human_review_decision"] = resume_value
        checkpoint["values"]["current_stage"] = (
            "completed" if resume_value == "approve" else "rejected"
        )
        checkpoint["interrupts"] = []
        checkpoint["next"] = []
        self._put(workflow_id, checkpoint)
        return checkpoint["values"]

    def update_state(self, values: dict, *, workflow_id: uuid.UUID) -> None:
        checkpoint = self._get(workflow_id)
        checkpoint["values"].update(values)
        self._put(workflow_id, checkpoint)

    def regenerate_documentation(self, state) -> dict:
        self.root._generations += 1
        return _draft(state["regeneration_attempt"] + 1)


# --- harness --------------------------------------------------------------------


class Harness:
    def __init__(self, max_regenerations: int = 3) -> None:
        self.database = FakeDatabase()
        self.runtime = FakeRuntime(self.database)
        self.faults = Faults()
        self.sessions: list[FakeSession] = []
        self.audit_sessions: list[FakeSession] = []
        self.doctor = SimpleNamespace(id=uuid.uuid4(), role=UserRole.DOCTOR)
        self.encounter = SimpleNamespace(
            id=uuid.uuid4(),
            patient_id=uuid.uuid4(),
            status=EncounterStatus.IN_PROGRESS,
            assigned_doctor_id=self.doctor.id,
        )
        self.intake = SimpleNamespace(id=uuid.uuid4())
        self.workflow_id = compute_workflow_id(self.encounter.id)
        self.resume_endpoint = f"POST /api/v1/workflows/{self.workflow_id}/resume"

        app = FastAPI()
        register_exception_handlers(app)
        app.middleware("http")(correlation_id_middleware)
        app.include_router(workflows.router, prefix="/api/v1")

        def _get_db() -> Generator[FakeSession, None, None]:
            session = FakeSession(self.database)
            self.sessions.append(session)
            try:
                yield session
            finally:
                session.close()

        def _audit_session() -> FakeSession:
            session = FakeSession(
                self.database, fail_commit=self.faults.fail_independent_audit_commit
            )
            self.audit_sessions.append(session)
            return session

        def _idempotency(db: FakeSession = Depends(get_db)) -> IdempotencyService:
            service = IdempotencyService(db)  # type: ignore[arg-type]
            service._repository = FakeIdempotencyRepository(db, self.faults)  # type: ignore[assignment]
            return service

        def _orchestration(db: FakeSession = Depends(get_db)) -> WorkflowOrchestrationService:
            service = WorkflowOrchestrationService(
                db,  # type: ignore[arg-type]
                self.runtime,  # type: ignore[arg-type]
                regeneration_policy=RegenerationPolicy(max_regenerations),
                audit_session_factory=_audit_session,  # type: ignore[arg-type]
            )
            service._encounters = SimpleNamespace(  # type: ignore[assignment]
                get_scoped_encounter=lambda encounter_id, *, current_user: self.encounter
            )
            service._intake_records = SimpleNamespace(  # type: ignore[assignment]
                # A real intake record keeps its id across reads; preparation
                # (AUD-026) and the transaction must see the same record.
                list_for_encounter=lambda encounter_id, *, limit, offset: ([self.intake], 1)
            )
            service._audit = FakeAudit(db, self.faults)  # type: ignore[assignment]
            service._revisions = FakeRevisions(db)  # type: ignore[assignment]
            service._review_decisions = FakeReviewDecisions(db)  # type: ignore[assignment]
            service._clinical_documents = FakeDocuments(db, self.faults)  # type: ignore[assignment]
            return service

        app.dependency_overrides[get_db] = _get_db
        app.dependency_overrides[get_idempotency_service] = _idempotency
        app.dependency_overrides[get_workflow_orchestration_service] = _orchestration
        app.dependency_overrides[require_any_role] = lambda: self.doctor
        self.client = TestClient(app, raise_server_exceptions=False)

    # requests
    def start(self, key: str):
        return self.client.post(
            "/api/v1/workflows",
            json={"encounter_id": str(self.encounter.id)},
            headers={"Idempotency-Key": key},
        )

    def resume(self, key: str | None, **payload):
        headers = {"Idempotency-Key": key} if key is not None else {}
        return self.client.post(
            f"/api/v1/workflows/{self.workflow_id}/resume", json=payload, headers=headers
        )

    def read(self):
        return self.client.get(f"/api/v1/workflows/{self.workflow_id}")

    # committed state
    def committed(self, table: str) -> list:
        return list(self.database.committed[table].values())

    def audit_actions(self) -> list[str]:
        return [event.action for event in self.committed("audit")]

    def idempotency_row(self, key: str, endpoint: str, caller_id=None):
        # Rows are scoped to the caller (AUD-040); this harness's service has none.
        return self.database.committed["idempotency"].get((key, endpoint, caller_id))

    def empty_reservations(self) -> list:
        return [row for row in self.committed("idempotency") if row.response_status_code is None]

    def checkpoint(self) -> dict:
        return self.runtime.checkpoints[self.workflow_id]

    def started(self) -> None:
        assert self.start("start-key").status_code == 201


APPROVE = {"decision": "approve"}
REJECT = {"decision": "reject", "rejection_reason": "Synthetic reason."}
REGENERATE = {"decision": "reject", "rejection_reason": "Synthetic reason.", "regenerate": True}
RESUMES = pytest.mark.parametrize(
    "payload", [APPROVE, REJECT, REGENERATE], ids=["approve", "reject", "regenerate"]
)


def _error_code(response) -> str:
    return response.json()["error_code"]


# --- successful operations: one transaction boundary ---------------------------------


def test_one_request_shares_one_session_and_start_commits_once() -> None:
    harness = Harness()
    first = harness.start("k1")
    assert first.status_code == 201
    assert len(harness.sessions) == 1
    assert harness.sessions[0].events == ["advisory_lock", "commit"]

    replay = harness.start("k1")
    assert replay.status_code == 201
    assert replay.json() == first.json()
    assert harness.runtime.generations == 1


@RESUMES
def test_resume_stores_its_replay_response_in_the_single_commit(payload) -> None:
    harness = Harness()
    harness.started()
    response = harness.resume("r1", **payload)
    assert response.status_code == 200
    # One commit: lock, domain rows, audits and stored response together.
    assert harness.sessions[-1].events == ["advisory_lock", "commit"]
    row = harness.idempotency_row("r1", harness.resume_endpoint)
    assert row.response_status_code == 200
    assert row.response_body == response.json()
    assert harness.empty_reservations() == []

    generations_before_replay = harness.runtime.generations
    replay = harness.resume("r1", **payload)
    assert replay.status_code == 200
    assert replay.json() == response.json()
    if payload.get("regenerate"):
        # AUD-026: a regeneration replay is answered from the stored response
        # before anything is reserved (and before any model call).
        assert harness.sessions[-1].events == []
        assert harness.runtime.generations == generations_before_replay
    else:
        assert harness.sessions[-1].events == ["rollback"]


@RESUMES
def test_resume_without_a_key_still_commits_once(payload) -> None:
    harness = Harness()
    harness.started()
    assert harness.resume(None, **payload).status_code == 200
    assert harness.sessions[-1].events == ["advisory_lock", "commit"]
    assert harness.committed("idempotency") == [harness.idempotency_row("start-key", START)]


def test_existing_resume_rules_and_audits_remain() -> None:
    approved = Harness()
    approved.started()
    assert approved.resume("a1", **APPROVE).status_code == 200
    assert len(approved.committed("document")) == 1
    assert [r.clinical_document_id is not None for r in approved.committed("revision")] == [True]
    assert {
        AuditAction.WORKFLOW_STARTED.value,
        AuditAction.WORKFLOW_HUMAN_REVIEW_DECIDED.value,
        AuditAction.WORKFLOW_COMPLETED.value,
    } <= set(approved.audit_actions())

    rejected = Harness()
    rejected.started()
    assert rejected.resume("j1", **REJECT).status_code == 200
    assert rejected.committed("document") == []
    assert AuditAction.WORKFLOW_REJECTED.value in rejected.audit_actions()

    regenerated = Harness()
    regenerated.started()
    body = regenerated.resume("g1", **REGENERATE).json()
    assert body["status"] == "waiting_for_human_review"
    assert body["regeneration_attempt"] == 1
    assert {
        AuditAction.WORKFLOW_REGENERATION_REQUESTED.value,
        AuditAction.WORKFLOW_REGENERATION_COMPLETED.value,
    } <= set(regenerated.audit_actions())

    missing_reason = Harness()
    missing_reason.started()
    response = missing_reason.resume("m1", decision="reject")
    assert _error_code(response) == "workflow_rejection_reason_required"
    assert missing_reason.empty_reservations() == []


@pytest.mark.parametrize(
    "payload,code",
    [(APPROVE, "workflow_approve_not_allowed"), (REGENERATE, "workflow_regenerate_not_allowed")],
    ids=["approve", "regenerate"],
)
def test_only_the_assigned_doctor_may_approve_or_regenerate(payload, code) -> None:
    harness = Harness()
    harness.started()
    harness.encounter.assigned_doctor_id = uuid.uuid4()

    response = harness.resume("x1", **payload)
    assert response.status_code == 403
    assert _error_code(response) == code
    assert harness.empty_reservations() == []
    assert harness.audit_sessions == []
    assert harness.checkpoint()["interrupts"] != []


# --- failed SQL work: no committed empty reservation ----------------------------------


def test_failed_sql_work_before_any_checkpoint_write_rolls_back_and_retries_cleanly() -> None:
    harness = Harness()
    harness.started()
    harness.faults.fail_create_document = True

    assert harness.resume("r1", **APPROVE).status_code == 500
    assert harness.sessions[-1].events == ["advisory_lock", "rollback"]
    assert harness.empty_reservations() == []
    assert harness.committed("document") == []
    assert harness.checkpoint()["interrupts"] != []

    harness.faults.fail_create_document = False
    retry = harness.resume("r1", **APPROVE)
    assert retry.status_code == 200
    assert len(harness.committed("document")) == 1
    assert harness.idempotency_row("r1", harness.resume_endpoint).response_status_code == 200


def test_failure_after_regeneration_rolls_back_and_the_same_key_completes_once() -> None:
    """Regeneration checkpoint and SQL effects share the request transaction.
    The retry repeats the model call (a paid call with a real
    provider) but commits exactly one revision."""

    harness = Harness()
    harness.started()
    harness.faults.fail_store_response = True

    assert harness.resume("r1", **REGENERATE).status_code == 500
    assert harness.empty_reservations() == []
    assert [r.generation_attempt for r in harness.committed("revision")] == [0]
    assert AuditAction.WORKFLOW_REGENERATION_COMPLETED.value not in harness.audit_actions()

    harness.faults.fail_store_response = False
    retry = harness.resume("r1", **REGENERATE)
    assert retry.status_code == 200
    assert [r.generation_attempt for r in harness.committed("revision")] == [0, 1]
    assert harness.runtime.generations == 3

    replay = harness.resume("r1", **REGENERATE)
    assert replay.json() == retry.json()
    assert harness.runtime.generations == 3


def test_failure_before_regeneration_audit_rolls_back_and_the_same_key_completes_once() -> None:
    harness = Harness()
    harness.started()
    harness.faults.fail_audit_actions = {AuditAction.WORKFLOW_REGENERATION_COMPLETED.value}

    assert harness.resume("r1", **REGENERATE).status_code == 500
    assert harness.empty_reservations() == []
    assert [r.generation_attempt for r in harness.committed("revision")] == [0]

    harness.faults.fail_audit_actions = set()
    assert harness.resume("r1", **REGENERATE).status_code == 200
    assert [r.generation_attempt for r in harness.committed("revision")] == [0, 1]


# --- regeneration limit: audited in its own transaction, key not stranded ------------


def test_regeneration_limit_is_audited_without_committing_the_reservation() -> None:
    harness = Harness(max_regenerations=1)
    harness.started()
    assert harness.resume("r1", **REGENERATE).status_code == 200
    generations = harness.runtime.generations

    limit = harness.resume("r2", **REGENERATE, expected_regeneration_attempt=1)
    assert limit.status_code == 409
    assert _error_code(limit) == "workflow_regeneration_limit_reached"
    assert harness.idempotency_row("r2", harness.resume_endpoint) is None
    assert harness.empty_reservations() == []
    assert harness.sessions[-1].events == ["advisory_lock", "rollback"]
    assert len(harness.audit_sessions) == 1
    assert harness.audit_sessions[0].events == ["commit"]

    limit_events = [
        event
        for event in harness.committed("audit")
        if event.action == AuditAction.WORKFLOW_REGENERATION_LIMIT_REACHED.value
    ]
    assert len(limit_events) == 1
    event = limit_events[0]
    assert event.actor_id == harness.doctor.id
    assert event.entity_type == "workflow"
    assert event.entity_id == harness.workflow_id
    origin = harness.checkpoint()["values"]["correlation_id"]
    assert event.event_metadata["correlation_id"] == origin
    assert event.event_metadata["generation_attempt"] == 1
    assert event.event_metadata["max_regeneration_attempts"] == 1

    # The same key is not stranded: the retry is refused (and audited) again.
    retry = harness.resume("r2", **REGENERATE, expected_regeneration_attempt=1)
    assert _error_code(retry) == "workflow_regeneration_limit_reached"
    assert harness.audit_actions().count(AuditAction.WORKFLOW_REGENERATION_LIMIT_REACHED.value) == 2
    assert harness.runtime.generations == generations
    assert [r.generation_attempt for r in harness.committed("revision")] == [0, 1]


def test_regeneration_limit_fails_closed_when_its_audit_cannot_commit() -> None:
    harness = Harness(max_regenerations=0)
    harness.started()
    harness.faults.fail_independent_audit_commit = True

    response = harness.resume("r1", **REGENERATE)
    assert response.status_code == 500
    assert harness.empty_reservations() == []
    assert harness.audit_sessions[0].events == ["rollback"]
    assert AuditAction.WORKFLOW_REGENERATION_LIMIT_REACHED.value not in harness.audit_actions()

    harness.faults.fail_independent_audit_commit = False
    retry = harness.resume("r1", **REGENERATE)
    assert _error_code(retry) == "workflow_regeneration_limit_reached"
    assert AuditAction.WORKFLOW_REGENERATION_LIMIT_REACHED.value in harness.audit_actions()


# --- checkpoint, application and replay rollback together -----------------------------


@pytest.mark.parametrize("payload", [APPROVE, REJECT], ids=["approve", "reject"])
@pytest.mark.parametrize("fault", ["store_response", "decided_audit"])
def test_failure_after_resume_checkpoint_rolls_back_and_retries(payload, fault) -> None:
    harness = Harness()
    harness.started()
    if fault == "store_response":
        harness.faults.fail_store_response = True
    else:
        harness.faults.fail_audit_actions = {AuditAction.WORKFLOW_HUMAN_REVIEW_DECIDED.value}

    assert harness.resume("r1", **payload).status_code == 500

    # Fixed: no committed empty reservation and no partial SQL work.
    assert harness.empty_reservations() == []
    assert harness.committed("document") == []
    assert AuditAction.WORKFLOW_HUMAN_REVIEW_DECIDED.value not in harness.audit_actions()
    assert harness.checkpoint()["interrupts"] != []
    assert harness.checkpoint()["values"]["clinical_document_id"] is None

    harness.faults.fail_store_response = False
    harness.faults.fail_audit_actions = set()
    retry = harness.resume("r1", **payload)
    assert retry.status_code == 200
    assert harness.audit_actions().count(AuditAction.WORKFLOW_HUMAN_REVIEW_DECIDED.value) == 1
    assert harness.resume("r1", **payload).json() == retry.json()


def test_failed_approval_leaves_no_dangling_document_id_or_read_repair() -> None:
    harness = Harness()
    harness.started()
    harness.faults.fail_audit_actions = {AuditAction.WORKFLOW_HUMAN_REVIEW_DECIDED.value}

    assert harness.resume("r1", **APPROVE).status_code == 500
    checkpoint = harness.checkpoint()
    assert checkpoint["values"]["human_review_decision"] is None
    assert checkpoint["values"]["clinical_document_id"] is None
    assert harness.committed("document") == []

    harness.faults.fail_audit_actions = set()
    assert harness.read().status_code == 200
    assert harness.committed("document") == []
    assert AuditAction.WORKFLOW_HUMAN_REVIEW_DECIDED.value not in harness.audit_actions()
    assert harness.resume("r1", **APPROVE).status_code == 200
    assert len(harness.committed("document")) == 1
    assert harness.audit_actions().count(AuditAction.WORKFLOW_HUMAN_REVIEW_DECIDED.value) == 1


@pytest.mark.parametrize("fault", ["store_response", "started_audit"])
def test_failure_after_start_checkpoint_rolls_back_and_retries(fault) -> None:
    harness = Harness()
    if fault == "store_response":
        harness.faults.fail_store_response = True
    else:
        harness.faults.fail_audit_actions = {AuditAction.WORKFLOW_STARTED.value}

    assert harness.start("k1").status_code == 500
    assert harness.empty_reservations() == []
    assert harness.committed("revision") == []
    assert harness.workflow_id not in harness.runtime.checkpoints

    harness.faults.fail_store_response = False
    harness.faults.fail_audit_actions = set()
    retry = harness.start("k1")
    assert retry.status_code == 201
    assert harness.runtime.generations == 2

    # The successful retry persisted the revision and audit together.
    assert harness.read().status_code == 200
    assert len(harness.committed("revision")) == 1
    assert harness.audit_actions().count(AuditAction.WORKFLOW_STARTED.value) == 1
