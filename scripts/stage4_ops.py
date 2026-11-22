"""Operate only the named Stage 4 disposable Compose project; never shared services.

Run with Python 3.12 from any directory; test actions need the backend virtualenv.
Secrets and resolved Compose configuration are never printed.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import os
import secrets
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SECRET_FILE = ROOT / "secrets/stage4-verified.env"
PROJECT = "mediflow-stage4-verified"
PORTS = (5565, 5566, 8086, 9266, 6366, 3006)


def qdrant_token(secret: str, collection: str, access: str) -> str:
    """Issue a local collection-scoped grant; operator refresh is required weekly."""

    def encode(value: dict) -> bytes:
        return base64.urlsafe_b64encode(json.dumps(value, separators=(",", ":")).encode()).rstrip(
            b"="
        )

    message = b".".join(
        (
            encode({"alg": "HS256", "typ": "JWT"}),
            encode(
                {
                    "exp": int(time.time()) + 7 * 86400,
                    "access": [{"collection": collection, "access": access}],
                }
            ),
        )
    )
    signature = hmac.new(secret.encode(), message, hashlib.sha256).digest()
    return (message + b"." + base64.urlsafe_b64encode(signature).rstrip(b"=")).decode()


def values() -> dict[str, str]:
    return dict(line.split("=", 1) for line in SECRET_FILE.read_text().splitlines() if line)


def compose(*args: str, capture: bool = False) -> subprocess.CompletedProcess:
    inventory = subprocess.run(
        [
            "docker",
            "ps",
            "-aq",
            "--filter",
            f"label=com.docker.compose.project={PROJECT}",
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    for container in inventory:
        purpose = subprocess.run(
            [
                "docker",
                "inspect",
                container,
                "--format",
                '{{index .Config.Labels "com.mediflow.purpose"}}',
            ],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        if purpose != "stage4-verified-disposable":
            raise RuntimeError("Refusing to operate a resource with unverified ownership")
    return subprocess.run(
        [
            "docker",
            "compose",
            "--env-file",
            str(SECRET_FILE),
            "-f",
            str(ROOT / "compose.stage4.yml"),
            "-p",
            PROJECT,
            *args,
        ],
        cwd=ROOT,
        check=True,
        capture_output=capture,
        text=True,
    )


def verify_database_identity() -> None:
    identity = compose(
        "exec",
        "-T",
        "db",
        "psql",
        "-U",
        "stage4",
        "-d",
        "mediflow_stage4",
        "-Atc",
        "SELECT system_identifier FROM pg_control_system()",
        capture=True,
    ).stdout.strip()
    path = SECRET_FILE.with_suffix(".identity")
    if path.exists():
        if path.read_text().strip() != identity:
            raise RuntimeError("Scratch database identity changed; refusing schema operations")
    else:
        path.write_text(identity, encoding="utf-8")
    print("PASS: disposable database cluster identity verified")


def request(
    path: str,
    *,
    user: str = "",
    password: str = "",
    payload: dict | None = None,
    method: str = "GET",
) -> tuple[int, dict]:
    headers = {"Content-Type": "application/json"}
    if user:
        token = base64.b64encode(f"{user}:{password}".encode()).decode()
        headers["Authorization"] = f"Basic {token}"
    req = urllib.request.Request(
        "http://127.0.0.1:9266" + path,
        headers=headers,
        method=method,
        data=json.dumps(payload).encode() if payload is not None else None,
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as exc:
        return exc.code, {}


def initialize() -> None:
    if SECRET_FILE.exists():
        raise RuntimeError("Secret file already exists; refusing to replace credentials")
    for resource in (("ps", "-aq"), ("volume", "ls", "-q")):
        existing = subprocess.run(
            ["docker", *resource, "--filter", f"label=com.docker.compose.project={PROJECT}"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        if existing:
            raise RuntimeError("Existing disposable resources require their original credentials")
    for port in PORTS:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", port))
    SECRET_FILE.parent.mkdir(exist_ok=True)
    with SECRET_FILE.open("x", encoding="utf-8") as output:
        for name in (
            "POSTGRES_PASSWORD",
            "ELASTIC_PASSWORD",
            "ELASTICSEARCH_PASSWORD",
            "ELASTICSEARCH_INGESTION_PASSWORD",
            "JWT_SECRET_KEY",
            "TRAFFIC_KEY_SECRET",
        ):
            output.write(f"{name}={secrets.token_hex(32)}\n")
        qdrant_admin = secrets.token_hex(32)
        output.write(f"QDRANT_ADMIN_KEY={qdrant_admin}\n")
        output.write(f"QDRANT_QUERY_KEY={qdrant_token(qdrant_admin, 'mediflow_knowledge', 'r')}\n")
        output.write(
            f"QDRANT_INGESTION_KEY={qdrant_token(qdrant_admin, 'mediflow_knowledge', 'rw')}\n"
        )
    os.chmod(SECRET_FILE, 0o600)
    print("PASS: private synthetic credentials generated; all disposable ports were free")


def provision_search() -> None:
    config = values()
    admin = {"user": "elastic", "password": config["ELASTIC_PASSWORD"]}
    # Query identity can read only; ingestion separately manages its exact index.
    role = {
        "cluster": ["monitor"],
        "indices": [
            {
                "names": ["mediflow_knowledge"],
                "privileges": ["read", "view_index_metadata"],
            }
        ],
    }
    code, _ = request("/_security/role/stage4_knowledge", payload=role, method="PUT", **admin)
    assert code == 200, "Role provisioning failed"
    code, _ = request(
        "/_security/user/stage4_app",
        method="PUT",
        payload={
            "password": config["ELASTICSEARCH_PASSWORD"],
            "roles": ["stage4_knowledge"],
        },
        **admin,
    )
    assert code == 200, "Application identity provisioning failed"
    ingestion_role = {
        "cluster": ["monitor"],
        "indices": [
            {
                "names": ["mediflow_knowledge"],
                "privileges": ["read", "write", "create_index", "manage"],
            }
        ],
    }
    assert (
        request("/_security/role/stage4_ingestion", payload=ingestion_role, method="PUT", **admin)[
            0
        ]
        == 200
    )
    assert (
        request(
            "/_security/user/stage4_ingestion",
            method="PUT",
            payload={
                "password": config["ELASTICSEARCH_INGESTION_PASSWORD"],
                "roles": ["stage4_ingestion"],
            },
            **admin,
        )[0]
        == 200
    )
    print("PASS: index-scoped application identity provisioned")


def search_probe() -> None:
    config = values()
    auth = {"user": "stage4_app", "password": config["ELASTICSEARCH_PASSWORD"]}
    assert request("/")[0] == 401, "Anonymous access was not rejected"
    assert request("/", user="stage4_app", password=secrets.token_urlsafe(48))[0] == 401
    assert request("/", **auth)[0] == 200
    assert request("/_security/user", **auth)[0] == 403
    assert request("/unrelated_index", method="PUT", payload={}, **auth)[0] == 403
    print("PASS: anonymous=401 invalid=401 authenticated=200 security=403 unrelated-index=403")


def vector_request(path: str, *, key: str = "", payload: dict | None = None) -> tuple[int, dict]:
    """Call only the owned local vector service; never print credentials or bodies."""
    headers = {"Content-Type": "application/json"}
    if key:
        headers["api-key"] = key
    request = urllib.request.Request(
        "http://127.0.0.1:6366" + path,
        headers=headers,
        data=json.dumps(payload).encode() if payload is not None else None,
        method="PUT" if payload is not None else "GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as exc:
        return exc.code, {}


def provision_vector() -> None:
    """Operator pre-provisions a missing collection; query/ingestion stay scoped."""
    config = values()
    path = "/collections/mediflow_knowledge"
    status, body = vector_request(path, key=config["QDRANT_ADMIN_KEY"])
    if status == 404:
        status, _ = vector_request(
            path,
            key=config["QDRANT_ADMIN_KEY"],
            payload={
                "vectors": {"size": 384, "distance": "Cosine"},
            },
        )
        if status != 200:
            raise RuntimeError("Owned vector collection provisioning failed")
    elif status != 200 or body["result"]["config"]["params"]["vectors"]["size"] != 384:
        raise RuntimeError("Existing vector identity/configuration mismatch; collection retained")
    if vector_request("/collections")[0] not in (401, 403):
        raise RuntimeError("Anonymous vector access was not rejected")
    if vector_request(path, key=config["QDRANT_QUERY_KEY"])[0] != 200:
        raise RuntimeError("Scoped query identity cannot read its vector collection")
    print(
        "PASS: operator provisioned collection; anonymous denied and scoped query access verified"
    )


def probe() -> None:
    for endpoint in ("health", "ready", "metrics"):
        with urllib.request.urlopen(f"http://127.0.0.1:8086/api/v1/{endpoint}", timeout=5) as r:
            body = json.load(r)
            assert r.status == 200
            if endpoint == "metrics":
                assert body["scope"] == "single_process"
            print(f"PASS: {endpoint}=200")


def offline_tests() -> None:
    if sys.argv[2:]:
        raise ValueError("This operator action accepts no forwarded Python or pytest options")
    subprocess.run(
        [sys.executable, str(ROOT / "backend/run_offline_tests.py")],
        cwd=ROOT / "backend",
        check=True,
    )


def rag_tests() -> None:
    config = values()
    admin = {"user": "elastic", "password": config["ELASTIC_PASSWORD"]}
    identity = "stage4_tests_" + secrets.token_hex(6)
    password = secrets.token_hex(32)
    role = {
        "cluster": ["monitor"],
        "indices": [
            {
                "names": ["mediflow_test_*"],
                "privileges": ["read", "write", "create_index", "manage"],
            }
        ],
    }
    assert request("/_security/role/" + identity, payload=role, method="PUT", **admin)[0] == 200
    try:
        assert (
            request(
                "/_security/user/" + identity,
                payload={"password": password, "roles": [identity]},
                method="PUT",
                **admin,
            )[0]
            == 200
        )
        env = dict(os.environ)
        env.update(
            {
                "APP_ENV": "test",
                "LLM_API_KEY": "",
                "LLM_LIVE_TESTS": "false",
                "EVALUATION_LIVE": "false",
                "TRAFFIC_CONTROLS_ENABLED": "false",
                "HF_HUB_OFFLINE": "1",
                "TRANSFORMERS_OFFLINE": "1",
                "DATABASE_URL": "postgresql+psycopg://offline@127.0.0.1:9/offline",
                "QDRANT_URL": "http://127.0.0.1:6366",
                "QDRANT_API_KEY": config["QDRANT_QUERY_KEY"],
                "QDRANT_TEST_SIGNING_KEY": config["QDRANT_ADMIN_KEY"],
                "ELASTICSEARCH_URL": "http://127.0.0.1:9266",
                "ELASTICSEARCH_USERNAME": identity,
                "ELASTICSEARCH_PASSWORD": password,
            }
        )
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "--noconftest",
                "-p",
                "ci_offline_guard",
                "-q",
                "--tb=short",
                "tests/test_rag_integration.py",
                "tests/test_knowledge_agent_rag_integration.py",
            ],
            cwd=ROOT / "backend",
            env=env,
            check=True,
        )
    finally:
        request("/_security/user/" + identity, method="DELETE", **admin)
        request("/_security/role/" + identity, method="DELETE", **admin)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=[
            "init",
            "infra",
            "migrate",
            "start",
            "ui",
            "probe",
            "search-probe",
            "stop",
            "offline-tests",
            "rag-tests",
        ],
    )
    args, extra = parser.parse_known_args()
    if extra and args.action != "offline-tests":
        parser.error("Extra arguments are only allowed for offline-tests")
    if args.action == "init":
        initialize()
    elif args.action == "infra":
        compose("up", "-d", "--wait", "db", "test-db", "elasticsearch", "qdrant")
        verify_database_identity()
        provision_search()
        provision_vector()
        search_probe()
    elif args.action == "migrate":
        verify_database_identity()
        compose("run", "--rm", "--no-deps", "api", "alembic", "upgrade", "head")
    elif args.action == "start":
        compose("up", "-d", "--wait", "api")
        probe()
    elif args.action == "ui":
        compose("--profile", "ui", "up", "-d", "--wait", "frontend")
    elif args.action == "probe":
        probe()
    elif args.action == "search-probe":
        search_probe()
    elif args.action == "offline-tests":
        offline_tests()
    elif args.action == "rag-tests":
        rag_tests()
    elif args.action == "stop":
        # Keep all volumes for recovery. There is deliberately no purge action.
        compose("--profile", "ui", "down", "--timeout", "30")
        print("PASS: disposable project stopped; volumes retained")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Suppress subprocess args, HTTP responses and environment values.
        print(
            f"FAIL: {type(exc).__name__}; review the service status and runbook",
            file=sys.stderr,
        )
        sys.exit(1)
