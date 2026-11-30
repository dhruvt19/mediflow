"""Actual frontend proxy/transport -> loopback FastAPI -> guarded PostgreSQL."""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import threading
import uuid
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1.router import api_router
from app.core.exception_handlers import register_exception_handlers
from app.dependencies.db import get_db
from app.models.audit_event import AuditEvent
from app.models.patient import Patient
from app.models.user import User
from tests.conftest import auth_header


def test_mf25_lost_response_replays_through_frontend_and_postgres(
    db_session: Session, admin_user: User, tmp_path: Path
) -> None:
    """No app lifespan/schema setup; use real routes, auth, services and commits."""
    db_session.commit()
    factory = sessionmaker(bind=db_session.get_bind(), expire_on_commit=False)
    app = FastAPI()
    register_exception_handlers(app)
    app.include_router(api_router)

    def database():
        with factory() as session:
            yield session

    app.dependency_overrides[get_db] = database
    ready = threading.Event()

    class ProbeServer(uvicorn.Server):
        async def startup(self, sockets=None) -> None:
            await super().startup(sockets)
            ready.set()

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    server = ProbeServer(
        uvicorn.Config(app, log_config=None, access_log=False, proxy_headers=False)
    )
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    try:
        assert ready.wait(30), "Guarded loopback API did not start"
        result_path = tmp_path / "result.json"
        suffix = "transport-" + uuid.uuid4().hex
        environment = os.environ.copy()
        environment.update(
            {
                "BACKEND_API_URL": f"http://127.0.0.1:{port}",
                "MF25_CONNECTED": "1",
                "MF25_TEST_TOKEN": auth_header(admin_user)["Authorization"].removeprefix("Bearer "),
                "MF25_PATIENT_SUFFIX": suffix,
                "MF25_RESULT_PATH": str(result_path),
            }
        )
        frontend = Path(__file__).resolve().parents[2] / "frontend"
        node = shutil.which("node")
        assert node, "Node.js is required for actual frontend integration"
        completed = subprocess.run(
            [
                node,
                "node_modules/vitest/vitest.mjs",
                "run",
                "--config",
                "vitest.connected.config.ts",
                "tests/transport-postgres.integration.test.ts",
                "--pool=threads",
                "--maxWorkers=1",
            ],
            cwd=frontend,
            env=environment,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        evidence = Path(os.environ["PHASE12_EVIDENCE_DIR"])
        (evidence / "frontend-connected.log").write_text(
            completed.stdout + completed.stderr, encoding="utf-8"
        )
        assert completed.returncode == 0, "Frontend integration failed; inspect its evidence log"
        result = json.loads(result_path.read_text())
        patient_id = uuid.UUID(result["patient_id"])
        with factory() as check:
            assert (
                check.scalar(
                    select(func.count()).select_from(Patient).where(Patient.last_name == suffix)
                )
                == 1
            )
            assert (
                check.scalar(
                    select(func.count())
                    .select_from(AuditEvent)
                    .where(
                        AuditEvent.entity_type == "patient",
                        AuditEvent.entity_id == patient_id,
                        AuditEvent.action == "patient.created",
                    )
                )
                == 1
            )
        (evidence / "frontend-connected-result.json").write_text(
            json.dumps(
                {
                    "same_idempotency_key": result["same_key"],
                    "patients": 1,
                    "creation_audits": 1,
                }
            ),
            encoding="utf-8",
        )
    finally:
        server.should_exit = True
        thread.join(timeout=30)
        sock.close()
        assert not thread.is_alive(), "Owned loopback API failed to stop"
