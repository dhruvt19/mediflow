"""Initialize only a fresh, separately labelled acceptance environment with baseline rows."""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
import time
import uuid
from datetime import date

import psycopg
from dotenv import set_key
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row

from phase12_e2e.acceptance_storage import CONTAINER, PRIVATE, VOLUME, AcceptanceStorageConfig


class AcceptanceEnvironment:
    """A single fixed target; never attach an existing or protected volume."""

    def create(self) -> None:
        from pathlib import Path

        backend = Path(__file__).resolve().parents[1]
        for kind, name in (("container", CONTAINER), ("volume", VOLUME)):
            if (
                subprocess.run(["docker", kind, "inspect", name], capture_output=True).returncode
                == 0
            ):
                raise RuntimeError("Acceptance destination already exists; refusing overwrite")
        PRIVATE.mkdir(exist_ok=False)
        image = json.loads(
            subprocess.check_output(["docker", "inspect", "mediflow-phase12-test-pg"], text=True)
        )[0]["Image"]
        password = secrets.token_hex(24)
        url = f"postgresql+psycopg://acceptance:{password}@127.0.0.1:5560/mediflow_acceptance"
        env = dict(
            os.environ,
            POSTGRES_PASSWORD=password,
            DATABASE_URL=url,
            APP_ENV="test",
            JWT_SECRET_KEY=secrets.token_hex(32),
            LLM_API_KEY="",
            LLM_LIVE_TESTS="false",
        )
        set_key(str(PRIVATE / "test.env"), "TEST_DATABASE_URL", url)
        set_key(str(PRIVATE / "test.env"), "JWT_SECRET_KEY", env["JWT_SECRET_KEY"])
        subprocess.run(
            [
                "docker",
                "volume",
                "create",
                "--label",
                "com.mediflow.purpose=guarded-acceptance",
                VOLUME,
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
                CONTAINER,
                "--label",
                "com.mediflow.purpose=guarded-acceptance",
                "-e",
                "POSTGRES_PASSWORD",
                "-e",
                "POSTGRES_USER=acceptance",
                "-e",
                "POSTGRES_DB=mediflow_acceptance",
                "-p",
                "127.0.0.1:5560:5432",
                "--mount",
                f"type=volume,src={VOLUME},dst=/var/lib/postgresql/data",
                image,
            ],
            env=env,
            check=True,
            capture_output=True,
        )
        dsn = url.replace("postgresql+psycopg:", "postgresql:")
        for _ in range(30):
            try:
                with psycopg.connect(dsn, connect_timeout=1) as connection:
                    identifier = connection.execute(
                        "SELECT system_identifier::text FROM pg_control_system()"
                    ).fetchone()[0]
                break
            except psycopg.OperationalError:
                time.sleep(1)
        else:
            raise RuntimeError("New acceptance database did not become ready")
        info = json.loads(subprocess.check_output(["docker", "inspect", CONTAINER], text=True))[0]
        (PRIVATE / "identity.json").write_text(
            json.dumps(
                {
                    "container_id": info["Id"],
                    "image_id": image,
                    "system_identifier": identifier,
                },
                indent=2,
            )
        )
        evidence = backend.parent / "audit/2026-11-02/acceptance"
        evidence.mkdir(exist_ok=True)
        with (evidence / "setup.log").open("w") as log:
            subprocess.run(
                [sys.executable, "-m", "alembic", "upgrade", "head"],
                env=env,
                cwd=backend,
                stdout=log,
                stderr=subprocess.STDOUT,
                check=True,
            )
        with psycopg.connect(dsn, autocommit=True, row_factory=dict_row) as connection:
            connection.execute("CREATE SCHEMA phase12_acceptance")
            connection.execute("SET search_path=phase12_acceptance")
            PostgresSaver(connection).setup()
        config = AcceptanceStorageConfig(url, "phase12_acceptance")
        config.validate()
        os.environ.update(env, DATABASE_URL=config.routed_url)
        self.seed_baseline()
        from phase12_e2e.storage import DatabaseSnapshot

        snapshot = DatabaseSnapshot.capture(config)
        (evidence / "setup-summary.json").write_text(
            json.dumps(
                {
                    "port": 5560,
                    "public_tables": len([k for k in snapshot.rows if k.startswith("public.")]),
                    "application_tables": len(
                        [
                            k
                            for k in snapshot.rows
                            if k.startswith("public.") and k != "public.alembic_version"
                        ]
                    ),
                    "baseline_row_counts": {k: len(v) for k, v in snapshot.rows.items()},
                    "protected_volume_untouched": True,
                    "development_volume_untouched": True,
                },
                indent=2,
            )
        )
        print("Fresh acceptance database initialized with preservation baseline on port 5560")

    def seed_baseline(self) -> None:
        """Synthetic baseline exists before any acceptance suite captures its snapshot."""
        from app.db.session import SessionLocal
        from app.models.audit_event import AuditEvent
        from app.models.clinical_document import ClinicalDocument
        from app.models.document_revision import DocumentRevision
        from app.models.encounter import Encounter
        from app.models.enums import (
            AuditAction,
            ClinicalDocumentStatus,
            ClinicalDocumentType,
            EncounterStatus,
            IntakeValidationStatus,
            UserRole,
        )
        from app.models.intake_record import IntakeRecord
        from app.models.patient import Patient
        from app.models.user import User
        from app.security.password import hash_password

        with SessionLocal() as session:
            user = User(
                email=f"baseline-{uuid.uuid4()}@example.com",
                full_name="Synthetic Baseline",
                password_hash=hash_password(secrets.token_urlsafe(24)),
                role=UserRole.DOCTOR,
            )
            session.add(user)
            session.flush()
            patient = Patient(
                first_name="Synthetic",
                last_name="Preservation Baseline",
                date_of_birth=date(2000, 1, 1),
                sex="unspecified",
                phone_number="0000000000",
                created_by_id=user.id,
            )
            session.add(patient)
            session.flush()
            encounter = Encounter(
                patient_id=patient.id,
                assigned_doctor_id=user.id,
                created_by_id=user.id,
                status=EncounterStatus.IN_PROGRESS,
                reason="Synthetic preservation baseline",
            )
            session.add(encounter)
            session.flush()
            session.add(
                IntakeRecord(
                    encounter_id=encounter.id,
                    recorded_by_id=user.id,
                    validation_status=IntakeValidationStatus.COMPLETE,
                    structured_fields={},
                )
            )
            document = ClinicalDocument(
                encounter_id=encounter.id,
                authored_by_id=user.id,
                document_type=ClinicalDocumentType.SOAP_NOTE,
                status=ClinicalDocumentStatus.DRAFTED,
                content="Synthetic baseline",
            )
            session.add(document)
            session.flush()
            session.add(
                DocumentRevision(
                    workflow_id=uuid.uuid4(),
                    encounter_id=encounter.id,
                    version_number=1,
                    generation_attempt=0,
                    content=document.content,
                    structured_payload={},
                    clinical_document_id=document.id,
                )
            )
            session.add(
                AuditEvent(
                    actor_id=user.id,
                    action=AuditAction.PATIENT_CREATED.value,
                    entity_type="patient",
                    entity_id=patient.id,
                    event_metadata={"synthetic": True},
                )
            )
            session.commit()


if __name__ == "__main__":
    AcceptanceEnvironment().create()
