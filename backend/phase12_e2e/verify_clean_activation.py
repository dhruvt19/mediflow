"""Verify the approved clean local environment, never the damaged database."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import httpx
import psycopg
from dotenv import dotenv_values
from sqlalchemy.engine import make_url

import app.models  # noqa: F401 - metadata only
from app.db.base import Base
from phase12_e2e.storage import ALEMBIC_HEAD


def main() -> None:
    backend = Path(__file__).resolve().parents[1]
    private = Path.home() / ".codex" / "mediflow-recovery-20261102"
    url = make_url(dotenv_values(backend / ".env")["DATABASE_URL"])
    if (url.host, url.port, url.database) != ("127.0.0.1", 5545, "mediflow_recovery"):
        raise RuntimeError("Only the approved clean development database is permitted")
    original = json.loads(
        subprocess.check_output(["docker", "inspect", "mediflow-phase12-test-pg"], text=True)
    )[0]
    if original["State"]["Running"]:
        raise RuntimeError("The damaged database must remain frozen")
    accounts = json.loads((private / "accounts.json").read_text())
    result: dict[str, object] = {"damaged_container_stopped": True, "live_provider_calls": 0}
    with httpx.Client(base_url="http://127.0.0.1:8000", timeout=30) as api:
        health = api.get("/api/v1/health")
        assert health.status_code == 200
        result["backend_health"] = health.status_code
        doctor = accounts["doctor"]
        login = api.post(
            "/api/v1/auth/login",
            data={
                "username": doctor["email"],
                "password": doctor["password"],
            },
        )
        assert login.status_code == 200
        result["doctor_login"] = login.status_code
    with httpx.Client(base_url="http://127.0.0.1:3000", timeout=60) as browser:
        assert browser.get("/login").status_code == 200
        admin = accounts["admin"]
        login = browser.post("/api/auth/login", json=admin)
        assert login.status_code == 200
        result["proxy_admin_login"] = login.status_code
        page = browser.get("/dashboard/patients")
        assert page.status_code == 200
        result["authenticated_patient_page"] = page.status_code
        payload = {
            "first_name": "Synthetic",
            "last_name": "ActivationCheck",
            "date_of_birth": "2000-01-01",
            "sex": "unspecified",
            "phone_number": "0000000000",
        }
        headers = {"Idempotency-Key": "clean-activation-20261102-patient"}
        first = browser.post("/api/patients", headers=headers, json=payload)
        replay = browser.post("/api/patients", headers=headers, json=payload)
        assert first.status_code == replay.status_code == 201
        assert first.json() == replay.json()
        result["proxy_patient_create_and_replay"] = first.status_code
    dsn = url.set(drivername="postgresql").render_as_string(hide_password=False)
    with psycopg.connect(dsn, options="-cdefault_transaction_read_only=on") as conn:
        tables = {
            row[0]
            for row in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname='public'")
        }
        expected = {table.name for table in Base.metadata.sorted_tables}
        assert expected <= tables
        marker = conn.execute("SELECT version_num FROM alembic_version").fetchone()[0]
        assert marker == ALEMBIC_HEAD
        count = conn.execute(
            "SELECT count(*) FROM idempotency_keys WHERE idempotency_key=%s",
            (headers["Idempotency-Key"],),
        ).fetchone()[0]
        assert count == 1
        patient_count = conn.execute(
            "SELECT count(*) FROM patients WHERE last_name='ActivationCheck'"
        ).fetchone()[0]
        assert patient_count == 1
        result.update(
            application_tables=len(expected),
            migration_marker=marker,
            one_patient_and_one_idempotency_record=True,
        )
        conn.rollback()
    evidence = backend.parent / "audit/2026-11-02/evidence/clean-activation-verification.json"
    evidence.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
