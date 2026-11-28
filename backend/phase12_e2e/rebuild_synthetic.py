"""Build a separate synthetic development database; never touch preserved storage."""

from __future__ import annotations

import json
import os
import secrets
import shutil
import socket
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

import psycopg
from dotenv import set_key


@dataclass(frozen=True)
class SyntheticRebuild:
    """Fixed isolated target: refuse occupied ports and existing storage."""

    container: str = "mediflow-recovery-20261102"
    volume: str = "mediflow_recovery_20261102"
    port: int = 5545
    database: str = "mediflow_recovery"

    def run(self) -> None:
        backend = Path(__file__).resolve().parents[1]
        private = Path.home() / ".codex" / "mediflow-recovery-20261102"
        private.mkdir(exist_ok=True)
        for kind, name in [("container", self.container), ("volume", self.volume)]:
            if (
                subprocess.run(
                    ["docker", kind, "inspect", name], capture_output=True, check=False
                ).returncode
                == 0
            ):
                raise RuntimeError("Recovery target already exists; refusing to overwrite")
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", self.port)) == 0:
                raise RuntimeError("Recovery port is occupied")
        original = json.loads(
            subprocess.check_output(["docker", "inspect", "mediflow-phase12-test-pg"], text=True)
        )[0]
        password = secrets.token_hex(24)
        url = f"postgresql+psycopg://mediflow:{password}@127.0.0.1:" f"{self.port}/{self.database}"
        env = dict(os.environ, POSTGRES_PASSWORD=password)
        subprocess.run(
            [
                "docker",
                "volume",
                "create",
                "--label",
                "com.mediflow.purpose=synthetic-rebuild",
                self.volume,
            ],
            check=True,
            capture_output=True,
        )
        subprocess.run(
            [
                "docker",
                "run",
                "-d",
                "--name",
                self.container,
                "--label",
                "com.mediflow.purpose=synthetic-rebuild",
                "--restart",
                "unless-stopped",
                "-e",
                "POSTGRES_PASSWORD",
                "-e",
                "POSTGRES_USER=mediflow",
                "-e",
                f"POSTGRES_DB={self.database}",
                "-p",
                f"127.0.0.1:{self.port}:5432",
                "-v",
                f"{self.volume}:/var/lib/postgresql/data",
                original["Image"],
            ],
            env=env,
            check=True,
            capture_output=True,
        )
        # Secrets remain outside Git and are never printed or put in Docker argv.
        (private / "database.env").write_text(f"DATABASE_URL={url}\n", encoding="utf-8")
        dsn = url.replace("postgresql+psycopg://", "postgresql://", 1)
        for _ in range(30):
            try:
                with psycopg.connect(dsn, connect_timeout=1) as conn:
                    if (
                        conn.execute(
                            "SELECT count(*) FROM pg_tables WHERE schemaname='public'"
                        ).fetchone()[0]
                        != 0
                    ):
                        raise RuntimeError("Fresh database unexpectedly has tables")
                break
            except psycopg.OperationalError:
                time.sleep(1)
        else:
            raise RuntimeError("Fresh PostgreSQL did not become ready")
        env = dict(
            os.environ,
            DATABASE_URL=url,
            APP_ENV="test",
            LLM_LIVE_TESTS="false",
            EVALUATION_LIVE="false",
            HF_HUB_OFFLINE="1",
            TRANSFORMERS_OFFLINE="1",
        )
        for args in [["-m", "alembic", "upgrade", "head"], ["-m", "alembic", "check"]]:
            completed = subprocess.run(
                [str(backend / ".venv/Scripts/python.exe"), *args],
                cwd=backend,
                env=env,
                capture_output=True,
                text=True,
            )
            (private / ("migration.log" if "upgrade" in args else "drift-check.log")).write_text(
                (completed.stdout + completed.stderr).replace(password, "[REDACTED]"),
                encoding="utf-8",
            )
            if completed.returncode:
                raise RuntimeError("New-database migration/check failed; configuration unchanged")
        os.environ.update(env)
        self.smoke(backend, private, url)
        existing = backend / ".env"
        backup = private / "backend.env.before-rebuild"
        if backup.exists():
            raise RuntimeError("Configuration backup already exists; refusing to overwrite")
        if existing.exists():
            shutil.copy2(existing, backup)
        set_key(str(existing), "DATABASE_URL", url)
        print(
            json.dumps(
                {
                    "result": "verified",
                    "container": self.container,
                    "volume": self.volume,
                    "port": self.port,
                    "database": self.database,
                    "original_volume": "untouched",
                    "evidence": str(private / "smoke.json"),
                }
            )
        )

    def smoke(self, backend: Path, private: Path, url: str) -> None:
        """Exercise real API/services/PostgreSQL with new synthetic accounts only."""
        from fastapi.testclient import TestClient

        import app.models  # noqa: F401
        from app.core.config import get_settings
        from app.db.base import Base
        from app.db.session import SessionLocal
        from app.main import create_app
        from app.models.enums import UserRole
        from app.schemas.user import UserCreate
        from app.services.auth_service import AuthService

        get_settings.cache_clear()
        assert get_settings().database_url == url
        # The "-a1" suffix guarantees a letter and a digit (AUD-006 password policy).
        admin_password = secrets.token_urlsafe(24) + "-a1"
        doctor_password = secrets.token_urlsafe(24) + "-a1"
        admin_email = "synthetic-admin@example.com"
        doctor_email = "synthetic-doctor@example.com"
        with SessionLocal() as session:
            AuthService(session).provision_admin(
                UserCreate(
                    email=admin_email,
                    password=admin_password,
                    full_name="Synthetic Recovery Admin",
                    role=UserRole.ADMIN,
                )
            )
        statuses = {}
        with TestClient(create_app()) as client:
            statuses["health"] = client.get("/api/v1/health").status_code
            login = client.post(
                "/api/v1/auth/login", data={"username": admin_email, "password": admin_password}
            )
            assert login.status_code == 200
            # AUD-006: only an authenticated administrator can create accounts.
            registered = client.post(
                "/api/v1/auth/register",
                headers={"Authorization": f"Bearer {login.json()['access_token']}"},
                json={
                    "email": doctor_email,
                    "password": doctor_password,
                    "full_name": "Synthetic Recovery Doctor",
                    "role": "doctor",
                },
            )
            assert registered.status_code == 201
            statuses["doctor_registration"] = registered.status_code
            headers = {
                "Authorization": f"Bearer {login.json()['access_token']}",
                "Idempotency-Key": "synthetic-recovery-patient",
            }
            payload = {
                "first_name": "Synthetic",
                "last_name": "Recovery",
                "date_of_birth": "2000-01-01",
                "sex": "unspecified",
                "phone_number": "0000000000",
            }
            first = client.post("/api/v1/patients", headers=headers, json=payload)
            replay = client.post("/api/v1/patients", headers=headers, json=payload)
            assert first.status_code == replay.status_code == 201
            assert first.json() == replay.json()
            statuses["patient_creation_and_replay"] = 201
            headers["Idempotency-Key"] = "synthetic-recovery-encounter"
            encounter = client.post(
                "/api/v1/encounters",
                headers=headers,
                json={
                    "patient_id": first.json()["id"],
                    "assigned_doctor_id": registered.json()["id"],
                    "reason": "Synthetic recovery verification only",
                },
            )
            assert encounter.status_code == 201
            headers["Idempotency-Key"] = "synthetic-recovery-intake"
            intake = client.post(
                f"/api/v1/encounters/{encounter.json()['id']}/intake-records",
                headers=headers,
                json={"structured_fields": {"chief_complaint": "Synthetic"}},
            )
            assert intake.status_code == 201
            statuses["encounter_and_intake"] = 201
            assert client.get("/api/v1/audit-events", headers=headers).status_code == 200
        with psycopg.connect(url.replace("postgresql+psycopg://", "postgresql://", 1)) as conn:
            conn.execute("SET TRANSACTION READ ONLY")
            actual = {
                row[0]
                for row in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname='public'")
            }
            assert {table.name for table in Base.metadata.sorted_tables} <= actual
            assert conn.execute("SELECT count(*) FROM patients").fetchone()[0] == 1
            assert conn.execute("SELECT count(*) FROM audit_events").fetchone()[0] > 0
            assert (
                conn.execute(
                    "SELECT count(*) FROM idempotency_keys WHERE response_body IS NULL"
                ).fetchone()[0]
                == 0
            )
        (private / "accounts.json").write_text(
            json.dumps(
                {
                    "admin": {"email": admin_email, "password": admin_password},
                    "doctor": {"email": doctor_email, "password": doctor_password},
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        (private / "smoke.json").write_text(
            json.dumps(
                {
                    "statuses": statuses,
                    "all_application_tables_present": True,
                    "duplicate_patient_prevented": True,
                    "audit_persisted": True,
                    "unfinished_reservations": 0,
                    "live_provider_calls": 0,
                },
                indent=2,
            ),
            encoding="utf-8",
        )


if __name__ == "__main__":
    SyntheticRebuild().run()
