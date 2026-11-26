"""Stage 3 data-integrity acceptance on owned, disposable real stores (S03.07, S03.08).

Runs only through ``python -m phase12_e2e.ephemeral_environment --suite integrity``:
a fresh PostgreSQL migrated to head, fresh authenticated Elasticsearch and
Qdrant, and a private file store. Every test creates its own synthetic records,
disposable ``mediflow_test_*`` collection/index, and removes them afterwards.

Crash tests start a child process (``phase12_e2e.stage3_crash_child``) that
kills itself with ``os._exit`` at one boundary, so no cleanup code runs. The
parent then inspects durable state and runs recovery.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Generator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import KnowledgePublicationConflictError
from app.db.session import SessionLocal
from app.models.audit_event import AuditEvent
from app.models.enums import KnowledgeGenerationState, PatientFileDeletionState
from app.models.knowledge_generation import KnowledgeGeneration
from app.models.patient_file import PatientFile
from app.models.patient_file_deletion import PatientFileDeletion
from app.rag.hybrid import HybridRetriever
from app.rag.ingestion import GenerationRetention, IngestionService
from app.rag.retrievers import LexicalRetriever, SemanticRetriever
from phase12_e2e.connected_support import PASSWORD
from phase12_e2e.stage3_crash_child import (
    CRASH_EXIT,
    DELETE_BOUNDARIES,
    KNOWLEDGE_BOUNDARIES,
    knowledge_stack,
    stage3_document,
)
from phase12_e2e.storage import OwnedRecords, StorageConfig

BACKEND = Path(__file__).resolve().parents[1]
EVIDENCE = Path(os.environ.get("PHASE12_EVIDENCE_DIR", BACKEND / ".stage3-evidence"))


def _record(name: str, payload: dict[str, Any]) -> None:
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    with (EVIDENCE / "stage3-integrity.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({"check": name, **payload}, default=str) + "\n")


# --- actors ------------------------------------------------------------------


class Actors:
    def __init__(self, client: TestClient, records: OwnedRecords) -> None:
        self.client = client
        self.records = records
        self.tag = uuid.uuid4().hex[:12]
        self.users: dict[str, dict[str, Any]] = {}
        self.tokens: dict[str, str] = {}
        for actor, role in (("admin", "admin"), ("doctor", "doctor")):
            payload = {
                "email": f"stage3-{actor}-{self.tag}@example.com",
                "password": PASSWORD,
                "full_name": f"Stage3 {actor}",
                "role": role,
            }
            if role == "admin":
                from app.schemas.user import UserCreate, UserPublic
                from app.services.auth_service import AuthService

                with SessionLocal() as session:
                    user = UserPublic.model_validate(
                        AuthService(session).provision_admin(UserCreate(**payload))
                    ).model_dump(mode="json")
            else:
                response = client.post("/api/v1/auth/register", json=payload)
                assert response.status_code == 201, response.text
                user = response.json()
            records.track("users", user["id"])
            login = client.post(
                "/api/v1/auth/login", data={"username": user["email"], "password": PASSWORD}
            )
            assert login.status_code == 200
            self.users[actor] = user
            self.tokens[actor] = login.json()["access_token"]
        patient = self.call(
            "POST",
            "/api/v1/patients",
            "admin",
            json={
                "first_name": "Stage3",
                "last_name": f"Integrity-{self.tag}",
                "date_of_birth": "1990-01-01",
                "sex": "unspecified",
                "phone_number": f"000-{self.tag}",
            },
            expected=201,
        )
        records.track("patients", patient["id"])
        self.patient_id = patient["id"]

    def headers(self, actor: str, key: str | None = None) -> dict[str, str]:
        headers = {"Authorization": f"Bearer {self.tokens[actor]}"}
        if key:
            headers["Idempotency-Key"] = key
        return headers

    def call(
        self,
        method: str,
        path: str,
        actor: str,
        *,
        expected: int,
        key: str | None = None,
        **kwargs: Any,
    ) -> Any:
        response = self.client.request(method, path, headers=self.headers(actor, key), **kwargs)
        assert response.status_code == expected, (path, response.status_code, response.text)
        return response.json() if response.content else None

    def upload(self, data: bytes = b"%PDF-1.7 stage3 synthetic") -> dict[str, Any]:
        row = self.call(
            "POST",
            f"/api/v1/patients/{self.patient_id}/files",
            "admin",
            expected=201,
            files={"file": ("report.pdf", io.BytesIO(data), "application/pdf")},
            data={"original_filename": "report.pdf", "category": "lab_result"},
        )
        self.records.track("patient_files", row["id"])
        return row


@pytest.fixture
def actors(phase12_client: TestClient, phase12_records: OwnedRecords) -> Actors:
    return Actors(phase12_client, phase12_records)


def _stored_name(file_id: str) -> str:
    with SessionLocal() as session:
        row = session.get(PatientFile, uuid.UUID(file_id))
        assert row is not None
        return row.stored_filename


def _storage():  # noqa: ANN202
    from app.core.config import get_settings
    from app.services.file_storage import LocalFileStorage

    return LocalFileStorage(get_settings().file_storage_root)


def _jobs_for(file_id: str) -> list[PatientFileDeletion]:
    with SessionLocal() as session:
        return list(
            session.scalars(
                select(PatientFileDeletion).where(
                    PatientFileDeletion.patient_file_id == uuid.UUID(file_id)
                )
            )
        )


def _deleted_audits(file_id: str) -> int:
    with SessionLocal() as session:
        return session.scalar(
            select(func.count())
            .select_from(AuditEvent)
            .where(
                AuditEvent.action == "patient_file.deleted",
                AuditEvent.entity_id == uuid.UUID(file_id),
            )
        )


def _track_jobs(records: OwnedRecords, file_id: str) -> None:
    for job in _jobs_for(file_id):
        records.track("patient_file_deletions", job.id)


# --- S03.07: schema, constraints, migrations -----------------------------------


LANGGRAPH_TABLES = frozenset(
    {"checkpoints", "checkpoint_writes", "checkpoint_blobs", "checkpoint_migrations"}
)


def test_live_schema_matches_models_including_stage3_tables(phase12_storage: StorageConfig) -> None:
    import app.models  # noqa: F401 - register every table
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from app.db.base import Base
    from app.db.session import engine

    def application_owned(
        obj: Any, name: str | None, type_: str, reflected: bool, _to: Any
    ) -> bool:
        # LangGraph's PostgresSaver.setup() owns its checkpoint tables; Alembic never does.
        table = name if type_ == "table" else getattr(getattr(obj, "table", None), "name", None)
        return not (reflected and table in LANGGRAPH_TABLES)

    with engine.connect() as connection:
        diffs = compare_metadata(
            MigrationContext.configure(
                connection,
                opts={"compare_type": True, "include_object": application_owned},
            ),
            Base.metadata,
        )
        stage3 = connection.execute(
            text(
                "SELECT indexname, indexdef FROM pg_indexes "
                "WHERE tablename IN ('knowledge_generations','patient_file_deletions') "
                "ORDER BY 1"
            )
        ).all()
    rendered = [repr(diff) for diff in diffs]
    _record("schema_matches_models", {"differences": rendered, "stage3_indexes": stage3})
    assert rendered == []
    single_active = dict(stage3)["uq_knowledge_generations_single_active"]
    assert "UNIQUE" in single_active and "WHERE" in single_active


def test_database_refuses_a_second_active_generation(phase12_records: OwnedRecords) -> None:
    rows = []
    with SessionLocal() as session:
        for _ in range(2):
            row = KnowledgeGeneration(
                id=uuid.uuid4(),
                state=KnowledgeGenerationState.RETIRED,
                corpus_version="test",
                embedding_model="hash",
                embedding_dimension=384,
                document_count=0,
                chunk_count=0,
                manifest_sha256="0" * 64,
            )
            session.add(row)
            rows.append(row.id)
        session.commit()
    for identifier in rows:
        phase12_records.track("knowledge_generations", identifier)
    with SessionLocal() as session:
        active = session.scalar(
            select(func.count())
            .select_from(KnowledgeGeneration)
            .where(KnowledgeGeneration.state == KnowledgeGenerationState.ACTIVE)
        )
        assert active == 0, "test requires no pre-existing active generation"
        session.execute(
            text("UPDATE knowledge_generations SET state='active' WHERE id=:id"), {"id": rows[0]}
        )
        with pytest.raises(IntegrityError):
            session.execute(
                text("UPDATE knowledge_generations SET state='active' WHERE id=:id"),
                {"id": rows[1]},
            )
        session.rollback()
    _record("single_active_enforced_by_database", {"second_active_rejected": True})


# --- S03.03/S03.04 on real Qdrant + Elasticsearch + PostgreSQL -----------------


class RealKnowledge:
    def __init__(self, records: OwnedRecords) -> None:
        self.records = records
        suffix = uuid.uuid4().hex
        self.collection = f"mediflow_test_{suffix}"
        self.index = f"mediflow_test_{suffix}"
        from qdrant_client import QdrantClient
        from qdrant_client.models import Distance, VectorParams

        self._operator = QdrantClient(
            url=os.environ["QDRANT_URL"],
            api_key=os.environ["QDRANT_TEST_SIGNING_KEY"],
            timeout=20,
            check_compatibility=False,
        )
        self._operator.create_collection(
            self.collection, vectors_config=VectorParams(size=384, distance=Distance.COSINE)
        )
        self.semantic, self.lexical, self.embeddings, self.registry = knowledge_stack(
            self.collection, self.index
        )
        self.lexical.ensure_ready()

    def service(self, retention: GenerationRetention | None = None) -> IngestionService:
        return IngestionService(
            self.semantic,
            self.lexical,
            self.embeddings,
            generations=self.registry,
            retention=retention,
        )

    def retriever(self) -> HybridRetriever:
        return HybridRetriever(
            SemanticRetriever(self.semantic, self.embeddings),
            LexicalRetriever(self.lexical),
            generations=self.registry,
            embedding_model=self.embeddings.model_name,
            embedding_dimension=384,
            rrf_k=60,
            query_max_length=500,
        )

    def visible_versions(self) -> dict[str, set[str]]:
        retriever = self.retriever()
        result = {}
        for strategy in ("semantic", "lexical"):
            hits = retriever.retrieve("gown gloves contact isolation", top_k=10, strategy=strategy)
            assert hits.knowledge_generation_id == self.active_id()
            result[strategy] = {item.version for item in hits.results}
        return result

    def active_id(self) -> str | None:
        active = self.registry.active()
        return active.id if active else None

    def records_in(self, generation_id: str) -> tuple[int, int]:
        return (
            len(self.semantic.generation_manifest(generation_id)),
            len(self.lexical.generation_manifest(generation_id)),
        )

    def all_generations(self) -> list[KnowledgeGeneration]:
        with SessionLocal() as session:
            return list(session.scalars(select(KnowledgeGeneration)))

    def close(self) -> None:
        for generation in self.all_generations():
            self.records.track("knowledge_generations", generation.id)
        try:
            self._operator.delete_collection(self.collection)
        finally:
            self._operator.close()
            es = self.lexical._client  # noqa: SLF001 - owned disposable index
            if es.indices.exists(index=self.index):
                es.indices.delete(index=self.index)


@pytest.fixture
def knowledge(
    phase12_storage: StorageConfig, phase12_records: OwnedRecords
) -> Generator[RealKnowledge, None, None]:
    with SessionLocal() as session:
        assert (
            session.scalar(select(func.count()).select_from(KnowledgeGeneration)) == 0
        ), "integrity suite requires an empty publication history"
    stack = RealKnowledge(phase12_records)
    try:
        yield stack
    finally:
        stack.close()


EXPECT_V1 = {"semantic": {"1.0"}, "lexical": {"1.0"}}
EXPECT_V2 = {"semantic": {"2.0"}, "lexical": {"2.0"}}


def test_real_publish_update_rollback_and_purge(knowledge: RealKnowledge) -> None:
    service = knowledge.service(GenerationRetention(keep_retired=0, retired_grace=timedelta(0)))
    first = service.ingest_documents([stage3_document("1.0")])
    assert first.outcome == "published"
    assert knowledge.visible_versions() == EXPECT_V1
    assert service.ingest_documents([stage3_document("1.0")]).outcome == "unchanged"

    # Keep the retired generation for the rollback check below.
    keep = knowledge.service(GenerationRetention(keep_retired=1))
    second = keep.ingest_documents([stage3_document("2.0")])
    assert second.outcome == "published"
    assert knowledge.visible_versions() == EXPECT_V2

    keep.rollback(first.generation_id)
    assert knowledge.visible_versions() == EXPECT_V1
    keep.rollback(second.generation_id)
    assert knowledge.visible_versions() == EXPECT_V2

    report = service.collect_garbage()
    assert first.generation_id in report.purged
    assert knowledge.records_in(first.generation_id) == (0, 0)
    assert knowledge.visible_versions() == EXPECT_V2
    _record("real_publish_update_rollback_purge", {"purged": report.purged})


@pytest.mark.parametrize("failing", ["semantic", "lexical"])
def test_real_partial_backend_failure_keeps_active_generation(
    knowledge: RealKnowledge, failing: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.exceptions import KnowledgeBackendUnavailableError

    service = knowledge.service()
    assert service.ingest_documents([stage3_document("1.0")]).outcome == "published"
    target = knowledge.semantic if failing == "semantic" else knowledge.lexical

    def down(*_args: object, **_kwargs: object) -> int:
        raise KnowledgeBackendUnavailableError("injected")

    monkeypatch.setattr(target, "upsert", down)
    report = service.ingest_documents([stage3_document("2.0")])
    monkeypatch.undo()
    assert report.outcome == "failed"
    assert knowledge.records_in(report.generation_id) == (0, 0)
    assert knowledge.visible_versions() == EXPECT_V1
    _record("real_partial_failure", {"failing": failing, "staged": report.generation_id})


def test_real_concurrent_publishers_from_same_base(knowledge: RealKnowledge) -> None:
    from app.rag.generations import SqlGenerationRegistry

    base = knowledge.service().ingest_documents([stage3_document("1.0")])
    barrier = threading.Barrier(2, timeout=60)
    outcomes: dict[str, object] = {}

    def run(version: str) -> None:
        registry = SqlGenerationRegistry(SessionLocal)
        original = registry.mark_validated

        def validated_then_wait(generation_id: str) -> None:
            original(generation_id)
            barrier.wait()  # both are validated against the same base

        registry.mark_validated = validated_then_wait  # type: ignore[method-assign]
        # Separate SDK clients per thread, as separate publisher processes would have.
        semantic, lexical, embeddings, _ = knowledge_stack(knowledge.collection, knowledge.index)
        service = IngestionService(semantic, lexical, embeddings, generations=registry)
        try:
            outcomes[version] = service.ingest_documents([stage3_document(version)]).outcome
        except KnowledgePublicationConflictError:
            outcomes[version] = "conflict"

    threads = [threading.Thread(target=run, args=(version,)) for version in ("2.0", "3.0")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=120)
    assert sorted(map(str, outcomes.values())) == ["conflict", "published"]
    winner = next(version for version, outcome in outcomes.items() if outcome == "published")
    assert knowledge.visible_versions() == {"semantic": {winner}, "lexical": {winner}}
    states = sorted(generation.state.value for generation in knowledge.all_generations())
    assert states.count("active") == 1
    loser = next(g for g in knowledge.all_generations() if g.failure_reason == "publish_conflict")
    assert knowledge.records_in(str(loser.id)) == (0, 0)
    _record(
        "real_concurrent_publishers",
        {"base": base.generation_id, "outcomes": outcomes, "states": states},
    )


def _child(*arguments: str) -> int:
    result = subprocess.run(
        [sys.executable, "-m", "phase12_e2e.stage3_crash_child", *arguments],
        cwd=BACKEND,
        env=dict(os.environ),
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    return result.returncode


@pytest.mark.parametrize("boundary", KNOWLEDGE_BOUNDARIES)
def test_real_ingestion_crash_at_every_boundary_converges(
    knowledge: RealKnowledge, boundary: str
) -> None:
    service = knowledge.service(
        GenerationRetention(keep_retired=0, retired_grace=timedelta(0), stale_after=timedelta(0))
    )
    base = service.ingest_documents([stage3_document("1.0")]).generation_id

    code = _child(
        "knowledge",
        boundary,
        "--collection",
        knowledge.collection,
        "--index",
        knowledge.index,
        "--version",
        "2.0",
    )
    assert code == CRASH_EXIT, f"crash point not reached ({code})"
    published = boundary == "after_publish_commit"
    # Immediately after the crash readers see a complete, single generation.
    assert knowledge.visible_versions() == (EXPECT_V2 if published else EXPECT_V1)

    gc = service.collect_garbage()
    active = knowledge.active_id()
    leftovers = {
        str(g.id): g.state.value for g in knowledge.all_generations() if str(g.id) != active
    }
    assert set(leftovers.values()) <= {"purged"}, leftovers
    for generation_id in leftovers:
        assert knowledge.records_in(generation_id) == (0, 0)
    # A rerun of the interrupted publication converges to the intended state.
    rerun = service.ingest_documents([stage3_document("2.0")])
    assert rerun.outcome == ("unchanged" if published else "published")
    assert knowledge.visible_versions() == EXPECT_V2
    _record(
        "real_ingestion_crash",
        {"boundary": boundary, "base": base, "gc": gc.as_dict(), "rerun": rerun.outcome},
    )


# --- S03.05/S03.06/S03.08 attachments on real PostgreSQL + file store ----------


def test_real_delete_commits_job_then_removes_bytes_once(actors: Actors) -> None:
    row = actors.upload()
    name = _stored_name(row["id"])
    actors.call(
        "DELETE", f"/api/v1/patient-files/{row['id']}", "admin", expected=200, key=f"d-{row['id']}"
    )
    _track_jobs(actors.records, row["id"])
    (job,) = _jobs_for(row["id"])
    assert job.state is PatientFileDeletionState.COMPLETED and job.attempts == 1
    assert not _storage().exists(name)
    assert _deleted_audits(row["id"]) == 1
    # Idempotent replay: same response, no second job or audit event.
    actors.call(
        "DELETE", f"/api/v1/patient-files/{row['id']}", "admin", expected=200, key=f"d-{row['id']}"
    )
    actors.records.track_idempotency_key(
        f"d-{row['id']}", f"DELETE /api/v1/patient-files/{row['id']}"
    )
    assert len(_jobs_for(row["id"])) == 1 and _deleted_audits(row["id"]) == 1
    # Replay authorization is re-checked before any stored response is returned.
    actors.call(
        "DELETE", f"/api/v1/patient-files/{row['id']}", "doctor", expected=403, key=f"d-{row['id']}"
    )
    _record("real_delete_once", {"job_state": job.state.value, "attempts": job.attempts})


def test_real_audit_failure_rolls_back_row_job_and_keeps_bytes(
    actors: Actors, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services.audit_service import AuditService

    row = actors.upload()
    name = _stored_name(row["id"])
    original = AuditService.record

    def failing(self: AuditService, **kwargs: Any) -> Any:
        if kwargs.get("action") == "patient_file.deleted":
            raise RuntimeError("injected audit failure")
        return original(self, **kwargs)

    monkeypatch.setattr(AuditService, "record", failing)
    with pytest.raises(RuntimeError):
        actors.client.delete(f"/api/v1/patient-files/{row['id']}", headers=actors.headers("admin"))
    monkeypatch.undo()
    assert actors.call("GET", f"/api/v1/patient-files/{row['id']}", "admin", expected=200)
    assert _jobs_for(row["id"]) == [] and _deleted_audits(row["id"]) == 0
    assert _storage().exists(name)
    _record("real_audit_failure_atomic", {"row_kept": True, "bytes_kept": True})


@pytest.mark.parametrize("boundary", DELETE_BOUNDARIES)
def test_real_deletion_crash_at_every_boundary_converges(actors: Actors, boundary: str) -> None:
    from app.services.storage_maintenance import process_pending_deletions

    row = actors.upload()
    name = _stored_name(row["id"])
    code = _child(
        "attachment", boundary, "--user-id", actors.users["admin"]["id"], "--subject-id", row["id"]
    )
    assert code == CRASH_EXIT, f"crash point not reached ({code})"
    _track_jobs(actors.records, row["id"])
    jobs = _jobs_for(row["id"])
    if boundary == "delete_before_commit":
        # Rolled back: row, bytes and no job, exactly as before the request.
        assert jobs == [] and _deleted_audits(row["id"]) == 0
        assert _storage().exists(name)
        download = actors.client.get(
            f"/api/v1/patient-files/{row['id']}/content", headers=actors.headers("admin")
        )
        assert download.status_code == 200 and download.content.startswith(b"%PDF")
        _record("real_deletion_crash", {"boundary": boundary, "outcome": "rolled_back"})
        return
    (job,) = jobs
    assert job.state is PatientFileDeletionState.PENDING
    assert _storage().exists(name) is (boundary == "delete_after_commit")
    actors.call("GET", f"/api/v1/patient-files/{row['id']}", "admin", expected=404)

    report = process_pending_deletions(SessionLocal, _storage())
    (job,) = _jobs_for(row["id"])
    assert job.state is PatientFileDeletionState.COMPLETED
    assert not _storage().exists(name)
    assert _deleted_audits(row["id"]) == 1
    # Duplicate delivery after convergence is a no-op.
    assert process_pending_deletions(SessionLocal, _storage()).attempted == 0
    _record(
        "real_deletion_crash",
        {"boundary": boundary, "worker": report.as_dict(), "attempts": job.attempts},
    )


@pytest.mark.parametrize("boundary", ["upload_after_store", "upload_before_commit"])
def test_real_upload_crash_leaves_only_reclaimable_orphans(actors: Actors, boundary: str) -> None:
    from app.services.storage_maintenance import SqlCatalogue, reconcile

    before = {item.name for item in _storage().iter_objects()}
    code = _child(
        "attachment",
        boundary,
        "--user-id",
        actors.users["admin"]["id"],
        "--subject-id",
        actors.patient_id,
    )
    assert code == CRASH_EXIT, f"crash point not reached ({code})"
    listed = actors.call(
        "GET", f"/api/v1/patients/{actors.patient_id}/files", "admin", expected=200
    )
    assert listed["total"] == 0, "no row may be published by a crashed upload"
    orphans = {item.name for item in _storage().iter_objects()} - before
    assert len(orphans) == 1
    with SessionLocal() as session:
        dry = reconcile(SqlCatalogue(session), _storage(), retention=timedelta(0))
        assert orphans <= set(dry.orphans)
        applied = reconcile(SqlCatalogue(session), _storage(), retention=timedelta(0), apply=True)
    assert orphans <= set(applied.orphans_deleted)
    assert not orphans & {item.name for item in _storage().iter_objects()}
    _record("real_upload_crash", {"boundary": boundary, "orphans_reclaimed": len(orphans)})


def test_real_concurrent_workers_complete_a_job_once(actors: Actors) -> None:
    from app.services.patient_file_deletion_processor import PatientFileDeletionProcessor

    row = actors.upload()
    code = _child(
        "attachment",
        "delete_after_commit",
        "--user-id",
        actors.users["admin"]["id"],
        "--subject-id",
        row["id"],
    )
    assert code == CRASH_EXIT
    _track_jobs(actors.records, row["id"])
    (job,) = _jobs_for(row["id"])
    barrier = threading.Barrier(2, timeout=30)
    claimed: list[bool] = []

    def worker() -> None:
        with SessionLocal() as session:
            barrier.wait()
            result = PatientFileDeletionProcessor(session, _storage()).process(job.id)
            claimed.append(result is not None)
            time.sleep(0.5)  # hold the row lock while the other worker tries
            session.commit()

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    (job,) = _jobs_for(row["id"])
    assert sorted(claimed) == [False, True]
    assert job.state is PatientFileDeletionState.COMPLETED and job.attempts == 1
    _record("real_concurrent_workers", {"claimed": claimed, "attempts": job.attempts})


def test_real_operator_inspection_and_retry_keep_evidence(actors: Actors) -> None:
    from app.repositories.patient_file_deletion_repository import PatientFileDeletionRepository
    from app.services.patient_file_deletion_processor import PatientFileDeletionProcessor

    survivor = actors.upload(b"survivor bytes")
    name = _stored_name(survivor["id"])
    # A job that (wrongly) targets an object a surviving row still uses.
    with SessionLocal() as session:
        job = PatientFileDeletionRepository(session).enqueue(
            patient_file_id=uuid.uuid4(),
            patient_id=uuid.UUID(actors.patient_id),
            stored_filename=name,
            size_bytes=0,
            sha256="0" * 64,
            requested_by_id=uuid.UUID(actors.users["admin"]["id"]),
        )
        job_id = job.id
        session.commit()
    actors.records.track("patient_file_deletions", job_id)
    with SessionLocal() as session:
        PatientFileDeletionProcessor(session, _storage()).process(job_id)
        session.commit()

    actors.call("GET", "/api/v1/patient-file-deletions", "doctor", expected=403)
    actors.call(
        "POST",
        f"/api/v1/patient-file-deletions/{job_id}/retry",
        "doctor",
        expected=403,
        key=f"r-{job_id}",
    )
    page = actors.call("GET", "/api/v1/patient-file-deletions?state=blocked", "admin", expected=200)
    assert str(job_id) in {item["id"] for item in page["items"]}
    assert all("stored_filename" not in item for item in page["items"])
    retried = actors.call(
        "POST",
        f"/api/v1/patient-file-deletions/{job_id}/retry",
        "admin",
        expected=200,
        key=f"r-{job_id}",
    )
    actors.records.track_idempotency_key(
        f"r-{job_id}", f"POST /api/v1/patient-file-deletions/{job_id}/retry"
    )
    assert retried["state"] == "blocked" and retried["attempts"] == 2
    assert _storage().exists(name)
    with SessionLocal() as session:
        retries = session.scalar(
            select(func.count())
            .select_from(AuditEvent)
            .where(
                AuditEvent.action == "patient_file.deletion_retried",
                AuditEvent.entity_id == job_id,
            )
        )
    assert retries == 1
    _record("real_operator_retry", {"state": retried["state"], "audit_events": retries})


def test_real_audit_failure_rolls_back_unrelated_domain_write(
    actors: Actors, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Transaction/audit atomicity for an ordinary mutation (patient create)."""
    from app.services.audit_service import AuditService

    def failing(self: AuditService, **_kwargs: Any) -> Any:
        raise RuntimeError("injected audit failure")

    last_name = f"Atomic-{actors.tag}"
    monkeypatch.setattr(AuditService, "record", failing)
    with pytest.raises(RuntimeError):
        actors.client.post(
            "/api/v1/patients",
            headers=actors.headers("admin"),
            json={
                "first_name": "Stage3",
                "last_name": last_name,
                "date_of_birth": "1991-01-01",
                "sex": "unspecified",
                "phone_number": f"001-{actors.tag}",
            },
        )
    monkeypatch.undo()
    from app.models.patient import Patient

    with SessionLocal() as session:
        assert (
            session.scalar(
                select(func.count()).select_from(Patient).where(Patient.last_name == last_name)
            )
            == 0
        )
    _record("real_audit_atomicity_patient", {"row_written": False})
