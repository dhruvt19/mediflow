"""Provision and retire one receipt-bound, provider-free acceptance database.

Run from backend: python -m phase12_e2e.ephemeral_environment --evidence-dir PATH.
No shared container, volume, developer identity, credential or database is used.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path
from typing import Any

from phase12_e2e.ephemeral_rag import EphemeralRag, ephemeral_port

ROOT = Path(__file__).resolve().parents[1]
PURPOSE = "stage2-ephemeral"
POSTGRES_IMAGE = "postgres@sha256:cf78e76683b9ca8c5733cbbdce6c9262b45b6767934dd0a95e671f9a0fc20685"


class EphemeralEnvironment:
    """Own exactly one new memory-backed database and its private receipt."""

    def __init__(self, evidence: Path) -> None:
        self.run_id = secrets.token_hex(8)
        self.name = f"mediflow-stage2-{self.run_id}-db"
        self.schema = "phase12_stage2_" + self.run_id
        self.private = Path(tempfile.mkdtemp(prefix="mediflow-stage2-"))
        self.receipt_path = self.private / "identity.json"
        self.evidence = evidence.resolve()
        self.evidence.mkdir(parents=True, exist_ok=True)
        self.container_id: str | None = None
        self.environment = self._environment()
        self.receipt: dict[str, Any] = {}
        self.rag: EphemeralRag | None = None
        self.phase = "provisioning"

    def _environment(self) -> dict[str, str]:
        environment = dict(os.environ)
        # Environment values override every developer .env setting involved in tests.
        environment.update(
            APP_ENV="test",
            LLM_API_KEY="",
            LLM_LIVE_TESTS="false",
            EVALUATION_LIVE="false",
            HF_HUB_OFFLINE="1",
            TRANSFORMERS_OFFLINE="1",
            HF_HUB_DISABLE_IMPLICIT_TOKEN="1",
            HF_TOKEN="",
            HF_HOME=str(self.private / "huggingface"),
            JWT_SECRET_KEY=secrets.token_hex(32),
            TRAFFIC_CONTROLS_ENABLED="false",
            TRAFFIC_KEY_SECRET="",
            TRAFFIC_STORE_PATH=str(self.private / "unused-traffic.sqlite3"),
            FILE_STORAGE_ROOT=str(self.private / "files"),
            POSTGRES_PASSWORD=secrets.token_hex(32),
            PHASE12_EPHEMERAL_RECEIPT=str(self.receipt_path),
            PHASE12_CHECKPOINT_SCHEMA=self.schema,
            PHASE12_EVIDENCE_DIR=str(self.evidence),
            PHASE12_ISOLATED_ACCEPTANCE="0",
            ELASTICSEARCH_URL="http://127.0.0.1:9",
            ELASTICSEARCH_USERNAME="",
            ELASTICSEARCH_PASSWORD="",
            ELASTICSEARCH_INGESTION_USERNAME="",
            ELASTICSEARCH_INGESTION_PASSWORD="",
            QDRANT_URL="http://127.0.0.1:9",
            QDRANT_API_KEY="",
            QDRANT_INGESTION_API_KEY="",
            QDRANT_TEST_SIGNING_KEY="",
            RAG_SEPARATE_INGESTION_CREDENTIALS="false",
        )
        environment.pop("PGOPTIONS", None)
        return environment

    def docker(self, *arguments: str) -> str:
        """Capture raw Docker errors privately; callers never print arguments."""
        result = subprocess.run(
            ["docker", *arguments],
            env=self.environment,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=90,
            check=False,
        )
        if result.returncode:
            with (self.private / "docker-errors.log").open("a", encoding="utf-8") as stream:
                stream.write(result.stderr)
            raise RuntimeError("Owned test resource operation failed; private diagnostics retained")
        return result.stdout

    def create(self) -> None:
        """Allocate a fresh database; no historical resource is inspected as a template."""
        port = ephemeral_port()
        image = json.loads(self.docker("image", "inspect", POSTGRES_IMAGE))[0]
        image_id = image["Id"]
        # A unique name and absent persistent mounts prevent reuse of existing data.
        self.container_id = self.docker(
            "run",
            "-d",
            "--name",
            self.name,
            "--label",
            f"com.mediflow.purpose={PURPOSE}",
            "--label",
            f"com.mediflow.engineering-run={self.run_id}",
            "--tmpfs",
            "/var/lib/postgresql/data:rw,mode=0700",
            "-e",
            "POSTGRES_PASSWORD",
            "-e",
            "POSTGRES_USER=stage2",
            "-e",
            "POSTGRES_DB=mediflow_stage2_test",
            "-p",
            f"127.0.0.1:{port}:5432",
            image_id,
        ).strip()
        url = (
            "postgresql+psycopg://stage2:"
            + self.environment["POSTGRES_PASSWORD"]
            + f"@127.0.0.1:{port}/mediflow_stage2_test"
        )
        self.environment.update(DATABASE_URL=url, TEST_DATABASE_URL=url)
        import psycopg

        dsn = url.replace("postgresql+psycopg:", "postgresql:", 1)
        for _ in range(60):
            try:
                with psycopg.connect(dsn, connect_timeout=1) as connection:
                    identifier = connection.execute(
                        "SELECT system_identifier::text FROM pg_control_system()"
                    ).fetchone()[0]
                break
            except psycopg.OperationalError:
                time.sleep(1)
        else:
            raise RuntimeError("Owned test PostgreSQL did not become ready")
        self.receipt = {
            "run_id": self.run_id,
            "container_name": self.name,
            "container_id": self.container_id,
            "image_id": image_id,
            "image_repo_digests": image["RepoDigests"],
            "port": port,
            "system_identifier": identifier,
            "checkpoint_schema": self.schema,
        }
        self.receipt_path.write_text(json.dumps(self.receipt, indent=2), encoding="utf-8")
        (self.evidence / "owned-resources.json").write_text(
            json.dumps(self.receipt, indent=2), encoding="utf-8"
        )
        if os.name == "nt":
            owner = subprocess.check_output(["whoami"], text=True).strip()
            subprocess.run(
                [
                    "icacls",
                    str(self.private),
                    "/inheritance:r",
                    "/grant:r",
                    f"{owner}:(OI)(CI)(F)",
                    "SYSTEM:(OI)(CI)(F)",
                ],
                capture_output=True,
                check=True,
                timeout=30,
            )

    def initialize(self) -> None:
        """Run migrations/checkpoint setup only after full ownership validation."""
        from phase12_e2e.ephemeral_storage import EphemeralStorageConfig

        config = EphemeralStorageConfig(
            self.environment["DATABASE_URL"], self.schema, self.receipt_path
        )
        with (self.evidence / "migration.log").open("w", encoding="utf-8") as log:
            subprocess.run(
                [sys.executable, "-m", "alembic", "upgrade", "head"],
                cwd=ROOT,
                env=self.environment,
                stdout=log,
                stderr=subprocess.STDOUT,
                check=True,
                timeout=180,
            )
        import psycopg
        from langgraph.checkpoint.postgres import PostgresSaver
        from psycopg import sql

        with psycopg.connect(config.dsn, autocommit=True) as connection:
            connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(self.schema)))
            connection.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(self.schema)))
            PostgresSaver(connection).setup()
        config.validate()
        # Reuse the existing synthetic preservation fixture, never its fixed-target create().
        seed = (
            "from phase12_e2e.acceptance_setup import AcceptanceEnvironment; "
            "AcceptanceEnvironment().seed_baseline()"
        )
        environment = dict(self.environment, DATABASE_URL=config.routed_url)
        subprocess.run(
            [sys.executable, "-c", seed], cwd=ROOT, env=environment, check=True, timeout=60
        )
        self.environment["DATABASE_URL"] = config.routed_url

    def start_rag_services(self) -> None:
        """Fresh authenticated search/vector services only: no models, no corpus."""
        self.phase = "fresh search/vector services"
        self.rag = EphemeralRag(self.run_id, self.docker, self.environment, self.evidence)
        self.rag.start()

    def rehearse_stage3_migrations(self) -> None:
        """Owned downgrade/upgrade rehearsal of the Stage 3 migrations (S03.07)."""
        import psycopg

        self.phase = "stage 3 migration rollback rehearsal"
        direct_url = self.environment["TEST_DATABASE_URL"]
        environment = dict(self.environment, DATABASE_URL=direct_url)
        dsn = direct_url.replace("postgresql+psycopg:", "postgresql:", 1)
        tables = ("knowledge_generations", "patient_file_deletions")

        def present() -> dict[str, bool]:
            with psycopg.connect(dsn) as connection:
                return {
                    name: connection.execute(
                        "SELECT to_regclass(%s) IS NOT NULL", (f"public.{name}",)
                    ).fetchone()[0]
                    for name in tables
                }

        def alembic(*arguments: str) -> str:
            result = subprocess.run(
                [sys.executable, "-m", "alembic", *arguments],
                cwd=ROOT,
                env=environment,
                capture_output=True,
                text=True,
                check=True,
                timeout=180,
            )
            return result.stdout.strip()

        steps = [{"step": "head", "current": alembic("current"), "tables": present()}]
        alembic("downgrade", "5a1f8c3b7d29")
        steps.append({"step": "downgraded", "current": alembic("current"), "tables": present()})
        alembic("upgrade", "head")
        steps.append({"step": "upgraded", "current": alembic("current"), "tables": present()})
        passed = (
            all(steps[0]["tables"].values())
            and not any(steps[1]["tables"].values())
            and all(steps[2]["tables"].values())
            and steps[0]["current"] == steps[2]["current"]
        )
        (self.evidence / "stage3-migration-rehearsal.json").write_text(
            json.dumps({"status": "PASS" if passed else "FAIL", "steps": steps}, indent=2),
            encoding="utf-8",
        )
        if not passed:
            raise RuntimeError("Stage 3 migration rollback rehearsal failed")

    def initialize_rag(self) -> None:
        """Use fresh authenticated services and checked public model artifacts."""
        self.phase = "fresh search/vector services"
        self.rag = EphemeralRag(self.run_id, self.docker, self.environment, self.evidence)
        self.rag.start()
        self.phase = "public locked model download"
        download_environment = dict(
            self.environment,
            HF_HUB_OFFLINE="0",
            TRANSFORMERS_OFFLINE="0",
            HF_HUB_DISABLE_XET="1",
        )
        paths_file = self.private / "model-paths.json"
        with (self.evidence / "model-download.log").open("w", encoding="utf-8") as log:
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "phase12_e2e.prepare_models",
                    "--destination",
                    str(self.private / "models"),
                    "--evidence",
                    str(self.evidence / "model-integrity.json"),
                    "--paths",
                    str(paths_file),
                ],
                cwd=ROOT,
                env=download_environment,
                stdout=log,
                stderr=subprocess.STDOUT,
                check=True,
                timeout=600,
            )
        paths = json.loads(paths_file.read_text(encoding="utf-8"))
        self.environment.update(
            EMBEDDING_MODEL=paths["embedding"], RERANKER_MODEL=paths["reranker"]
        )
        self.phase = "real-model synthetic corpus ingestion"
        with (self.evidence / "corpus-ingestion.log").open("w", encoding="utf-8") as log:
            subprocess.run(
                [sys.executable, "-m", "phase12_e2e.prepare_rag"],
                cwd=ROOT,
                env=self.environment,
                stdout=log,
                stderr=subprocess.STDOUT,
                check=True,
                timeout=600,
            )

    def run(self, suite: str) -> int:
        """Execute an explicit provider-free selection with zero unexpected skips."""
        self.phase = "pytest:" + suite
        selections = {
            "lifecycle": [
                "phase12_e2e/test_lifecycle.py",
                "tests/test_orchestration_unit.py",
            ],
            "connected": [
                "phase12_e2e/test_connected.py",
                "tests/test_orchestration_unit.py",
                "tests/test_regeneration_policy.py",
                "tests/test_workflow_action_unit.py",
            ],
            "security": [
                "phase12_e2e/test_security_api.py",
                "phase12_e2e/test_p0_unit.py",
                "phase12_e2e/test_security_ai.py",
                "phase12_e2e/test_security_surface.py",
            ],
            "transport": ["tests/test_mf25_transport_integration.py"],
            # Stage 3: real-store crash/rollback/replay acceptance plus the
            # existing concurrency and invariant tests on a disposable database.
            "integrity": [
                "phase12_e2e/test_stage3_integrity.py",
                "tests/test_stage3_preservation.py",
                "tests/test_stage3_knowledge_generations.py",
                "tests/test_stage3_attachment_storage.py",
                "tests/test_rag_integration.py",
                "tests/test_knowledge_agent_rag_integration.py",
                "tests/test_rag_api.py",
                "tests/test_patient_files.py",
                "tests/test_appointments.py",
                "tests/test_appointment_error_classification.py",
                "tests/test_billing.py",
                "tests/test_patient_intake_concurrency.py",
                "tests/test_clinical_documents.py",
                "tests/test_clinical_proposal_persistence.py",
                "tests/test_clinical_proposal_decision.py",
                "tests/test_idempotency.py",
            ],
        }
        environment = self.environment
        if suite == "integrity":
            # Disposable mediflow_test_* indexes need the scoped test identity.
            environment = dict(
                self.environment,
                ELASTICSEARCH_USERNAME=self.environment["STAGE2_ES_TEST_USER"],
                ELASTICSEARCH_PASSWORD=self.environment["STAGE2_ES_TEST_PASSWORD"],
            )
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "--noconftest",
                "-p",
                "phase12_e2e.fixtures",
                *(
                    ["-p", "phase12_e2e.regression_fixtures"]
                    if suite in {"transport", "integrity"}
                    else []
                ),
                "-p",
                "ci_offline_guard",
                "-p",
                "no:cacheprovider",
                "-q",
                "-ra",
                "--tb=short",
                f"--junitxml={self.evidence / (suite + '.xml')}",
                *selections[suite],
            ],
            cwd=ROOT,
            env=environment,
            check=False,
            timeout=900,
        )
        if suite != "connected":
            return result.returncode
        # The SDK plumbing cases remain synthetic-model tests, separately identified.
        self.phase = "authenticated RAG SDK plumbing"
        environment = dict(
            self.environment,
            ELASTICSEARCH_USERNAME=self.environment["STAGE2_ES_TEST_USER"],
            ELASTICSEARCH_PASSWORD=self.environment["STAGE2_ES_TEST_PASSWORD"],
        )
        plumbing = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "--noconftest",
                "-p",
                "ci_offline_guard",
                "-q",
                "--tb=short",
                f"--junitxml={self.evidence / 'rag-plumbing.xml'}",
                "tests/test_rag_integration.py",
                "tests/test_knowledge_agent_rag_integration.py",
            ],
            cwd=ROOT,
            env=environment,
            timeout=180,
            check=False,
        )
        return result.returncode or plumbing.returncode

    def cleanup(self) -> None:
        """Remove only this newly created tmpfs container after identity verification."""
        try:
            if self.rag is not None:
                self.rag.cleanup()
        finally:
            self.cleanup_database()

    def cleanup_database(self) -> None:
        """Attempt database cleanup even if another owned service cleanup fails."""
        if self.container_id is None:
            return
        info = json.loads(self.docker("inspect", self.name))[0]
        if (
            info["Id"] != self.container_id
            or info["Config"]["Labels"].get("com.mediflow.engineering-run") != self.run_id
            or info["Config"]["Labels"].get("com.mediflow.purpose") != PURPOSE
            or any(m["Type"] in {"bind", "volume"} for m in info["Mounts"])
        ):
            raise RuntimeError("Cleanup refused: test resource identity changed")
        self.docker("rm", "--force", self.container_id)
        (self.evidence / "cleanup.json").write_text(
            json.dumps(
                {
                    "status": "PASS",
                    "removed_container": self.container_id,
                    "run_id": self.run_id,
                    "persistent_resources_deleted": False,
                }
            ),
            encoding="utf-8",
        )


def main() -> int:
    """Always attempt scoped cleanup and preserve failures as nonzero exits."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    parser.add_argument(
        "--suite",
        choices=("lifecycle", "connected", "security", "transport", "integrity"),
        default="connected",
    )
    args = parser.parse_args()
    environment = EphemeralEnvironment(args.evidence_dir)
    try:
        environment.create()
        environment.phase = "owned database migrations/checkpoint setup"
        environment.initialize()
        if args.suite == "integrity":
            environment.rehearse_stage3_migrations()
            environment.start_rag_services()
        elif args.suite != "transport":
            environment.initialize_rag()
        return environment.run(args.suite)
    except Exception as error:
        # Retain the actual failure, with all generated credentials redacted.
        details = traceback.format_exc()
        for name, value in environment.environment.items():
            if (
                value
                and len(value) >= 12
                and any(
                    part in name for part in ("PASSWORD", "SECRET", "TOKEN", "KEY", "DATABASE_URL")
                )
            ):
                details = details.replace(value, "[REDACTED]")
        (environment.evidence / "provisioning-failure.log").write_text(details, encoding="utf-8")
        (environment.evidence / "provisioning-failure.json").write_text(
            json.dumps(
                {"status": "FAIL", "phase": environment.phase, "error_type": type(error).__name__}
            ),
            encoding="utf-8",
        )
        raise
    finally:
        environment.cleanup()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        # No exception text: subprocess arguments/DSNs can contain synthetic secrets.
        print(
            "FAIL: isolated acceptance failed; retained evidence identifies the phase",
            file=sys.stderr,
        )
        sys.exit(1)
