"""AUD-026: no database lock (or request transaction work) spans a model call."""

from __future__ import annotations

import uuid

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.models.user import User
from app.orchestration.runtime import GraphRuntime
from app.services.workflow_orchestration_service import WorkflowOrchestrationService
from tests.conftest import auth_header
from tests.test_workflow_phase6 import _ready_encounter, _start


def _workflow_locks_held(workflow_id: uuid.UUID) -> int:
    """How many backends hold this workflow's advisory lock, seen independently.

    Only the workflow's own key is counted: this test harness keeps every
    request in one never-committed transaction, so locks other setup requests
    took (e.g. the patient-identity lock) are still present - in production
    those requests committed long before.
    """

    dsn = get_settings().database_url.replace("postgresql+psycopg://", "postgresql://", 1)
    with psycopg.connect(dsn, autocommit=True) as connection:
        key = connection.execute(
            "SELECT hashtext(%s)::bigint", (f"workflow-resume:{workflow_id}",)
        ).fetchone()[0]
        return connection.execute(
            "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' "
            "AND classid = %s::bigint::oid AND objid = %s::bigint::oid AND objsubid = 1",
            ((key >> 32) & 0xFFFFFFFF, key & 0xFFFFFFFF),
        ).fetchone()[0]


class _Observing:
    """Wraps a model-calling service and records the locks held when it runs."""

    def __init__(self, inner: object, method: str, seen: list[int], probe) -> None:  # noqa: ANN001
        self._inner = inner
        self._method = method
        self._seen = seen
        self._probe = probe

    def __getattr__(self, name: str):
        attribute = getattr(self._inner, name)
        if name != self._method:
            return attribute

        def observed(*args, **kwargs):
            self._seen.append(self._probe(args[0]))
            return attribute(*args, **kwargs)

        return observed


def test_the_draft_is_generated_with_no_workflow_lock_held(
    client: TestClient,
    admin_user: User,
    doctor_user: User,
    _shared_graph_runtime: GraphRuntime,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[int] = []
    preparer = _shared_graph_runtime._preparer  # noqa: SLF001 - test seam
    assert preparer is not None
    monkeypatch.setattr(
        preparer,
        "_documentation",
        _Observing(
            preparer._documentation,
            "generate",
            seen,
            lambda state: _workflow_locks_held(uuid.UUID(state["workflow_id"])),
        ),  # noqa: SLF001
    )
    encounter = _ready_encounter(client, admin_user, doctor_user)

    started = _start(client, doctor_user, encounter["id"])

    assert started["status"] == "waiting_for_human_review"
    assert seen == [0], f"advisory locks held during the model call: {seen}"


def test_regeneration_calls_the_model_before_the_request_takes_any_lock(
    client: TestClient,
    admin_user: User,
    doctor_user: User,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The resume request's order of events: model first, then lock, then writes.

    (Counting locks cannot work here: this harness never commits, so the
    start request's workflow lock is still held. The order of events within
    the resume request is the property AUD-026 needs.)
    """

    encounter = _ready_encounter(client, admin_user, doctor_user)
    started = _start(client, doctor_user, encounter["id"])
    events: list[str] = []
    original_regenerate = GraphRuntime.regenerate_documentation
    original_lock = WorkflowOrchestrationService._acquire_workflow_lock

    def regenerate(self, state):  # noqa: ANN001
        events.append("model")
        return original_regenerate(self, state)

    def lock(self, workflow_id):  # noqa: ANN001
        events.append("lock")
        return original_lock(self, workflow_id)

    monkeypatch.setattr(GraphRuntime, "regenerate_documentation", regenerate)
    monkeypatch.setattr(WorkflowOrchestrationService, "_acquire_workflow_lock", lock)

    response = client.post(
        f"/api/v1/workflows/{started['workflow_id']}/resume",
        json={"decision": "reject", "rejection_reason": "Add the allergy.", "regenerate": True},
        headers=auth_header(doctor_user),
    )

    assert response.status_code == 200, response.text
    assert response.json()["regeneration_attempt"] == 1
    assert events == ["model", "lock"], events


def test_a_replayed_start_does_not_call_the_model_again(
    client: TestClient,
    admin_user: User,
    doctor_user: User,
    _shared_graph_runtime: GraphRuntime,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[int] = []
    preparer = _shared_graph_runtime._preparer  # noqa: SLF001
    monkeypatch.setattr(
        preparer,
        "_documentation",
        _Observing(
            preparer._documentation,
            "generate",
            seen,
            lambda state: _workflow_locks_held(uuid.UUID(state["workflow_id"])),
        ),  # noqa: SLF001
    )
    encounter = _ready_encounter(client, admin_user, doctor_user)
    headers = {**auth_header(doctor_user), "Idempotency-Key": "start-replay-1"}

    first = client.post(
        "/api/v1/workflows", json={"encounter_id": encounter["id"]}, headers=headers
    )
    second = client.post(
        "/api/v1/workflows", json={"encounter_id": encounter["id"]}, headers=headers
    )

    assert first.status_code == second.status_code == 201
    assert second.json() == first.json()
    assert len(seen) == 1, "a replay must be answered from the stored response"
