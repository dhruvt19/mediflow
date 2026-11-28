"""Independent-audit disposable live stack (PostgreSQL + Elasticsearch + Qdrant).

Every container is new, labelled com.mediflow.purpose=independent-audit with a
random run id, bound to 127.0.0.1 high ports, with generated credentials.
Nothing shared (5432/5543/5544/5545, mediflow-elasticsearch, mediflow-qdrant)
is touched. State (including generated disposable secrets) lives only in the
private scratchpad state file.

Usage (cwd = backend):
  python live_stack.py up       # containers + migrations + users + traffic store
  python live_stack.py env      # print shell exports for backend processes (no output of LLM key)
  python live_stack.py down     # remove only this run's labelled containers/volume
"""

from __future__ import annotations

import json
import secrets
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import jwt

SCRATCH = Path(__file__).resolve().parent
STATE = SCRATCH / "live" / "state.json"
PURPOSE = "independent-audit"
PG_IMAGE = "postgres@sha256:cf78e76683b9ca8c5733cbbdce6c9262b45b6767934dd0a95e671f9a0fc20685"
ES_IMAGE = (
    "docker.elastic.co/elasticsearch/elasticsearch@sha256:"
    "bbac63ecd50e9263565fbb616172a5287d5f99e486d76453e81e32cafcba3838"
)
QD_IMAGE = "qdrant/qdrant@sha256:12364fe851b9f17356fc88189fc06d1b521262e04659ec7345975b00c9246a10"
PROTECTED = {5432, 5433, 5434, 5543, 5544, 5545, 6333, 6334, 9000, 9200, 8000, 3000}


def port() -> int:
    import random
    for _ in range(200):
        p = random.randint(41000, 48000)
        if p in PROTECTED:
            continue
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", p))
            except OSError:
                continue
        return p
    raise RuntimeError("no port")


def docker(*args: str, env: dict[str, str] | None = None) -> str:
    import os

    r = subprocess.run(
        ["docker", *args],
        capture_output=True,
        text=True,
        env={**os.environ, **(env or {})},
        timeout=180,
        check=False,
    )
    if r.returncode:
        raise RuntimeError(f"docker {args[0]} failed: {r.stderr[-400:]}")
    return r.stdout.strip()


def up() -> None:
    if STATE.exists():
        raise SystemExit("state exists; run down first")
    STATE.parent.mkdir(parents=True, exist_ok=True)
    run = secrets.token_hex(6)
    s: dict[str, object] = {"run_id": run, "containers": {}, "volumes": []}
    labels = ["--label", f"com.mediflow.purpose={PURPOSE}", "--label", f"com.mediflow.audit-run={run}"]
    pg_pw, es_pw, qd_key = secrets.token_hex(24), secrets.token_hex(24), secrets.token_hex(32)
    pg_port, es_port, qd_port = port(), port(), port()
    vol = f"mediflow-audit-{run}-pgdata"
    docker("volume", "create", *labels, vol)
    s["volumes"].append(vol)  # type: ignore[union-attr]
    s["containers"]["pg"] = docker(  # type: ignore[index]
        "run", "-d", "--name", f"mediflow-audit-{run}-pg", *labels,
        "-e", "POSTGRES_PASSWORD", "-e", "POSTGRES_USER=audit", "-e", "POSTGRES_DB=mediflow_audit",
        "-v", f"{vol}:/var/lib/postgresql/data", "-p", f"127.0.0.1:{pg_port}:5432", PG_IMAGE,
        env={"POSTGRES_PASSWORD": pg_pw},
    )
    s["containers"]["es"] = docker(  # type: ignore[index]
        "run", "-d", "--name", f"mediflow-audit-{run}-es", *labels, "--memory", "1536m",
        "--tmpfs", "/usr/share/elasticsearch/data:rw,uid=1000,gid=0,mode=0750,size=256m",
        "-e", "ELASTIC_PASSWORD", "-e", "discovery.type=single-node",
        "-e", "xpack.security.enabled=true", "-e", "xpack.security.http.ssl.enabled=false",
        "-e", "xpack.ml.enabled=false", "-e", "ingest.geoip.downloader.enabled=false",
        "-e", "ES_JAVA_OPTS=-Xms512m -Xmx512m", "-p", f"127.0.0.1:{es_port}:9200", ES_IMAGE,
        env={"ELASTIC_PASSWORD": es_pw},
    )
    s["containers"]["qd"] = docker(  # type: ignore[index]
        "run", "-d", "--name", f"mediflow-audit-{run}-qdrant", *labels, "--memory", "512m",
        "--tmpfs", "/qdrant/storage:rw,mode=0755,size=128m",
        "-e", "QDRANT__SERVICE__API_KEY", "-e", "QDRANT__SERVICE__JWT_RBAC=true",
        "-p", f"127.0.0.1:{qd_port}:6333", QD_IMAGE,
        env={"QDRANT__SERVICE__API_KEY": qd_key},
    )
    STATE.write_text(json.dumps(s, indent=2))
    es_url, qd_url = f"http://127.0.0.1:{es_port}", f"http://127.0.0.1:{qd_port}"
    for _ in range(120):
        try:
            a = httpx.get(es_url + "/_cluster/health", auth=("elastic", es_pw), timeout=2)
            b = httpx.get(qd_url + "/collections", headers={"api-key": qd_key}, timeout=2)
            if a.status_code == 200 and b.status_code == 200:
                break
        except httpx.HTTPError:
            pass
        time.sleep(2)
    else:
        raise RuntimeError("services not ready")
    ns = "mediflow_audit_" + run
    creds: dict[str, str] = {}
    with httpx.Client(base_url=es_url, auth=("elastic", es_pw), timeout=20) as admin:
        for kind, grants in (("query", ["read", "view_index_metadata"]),
                             ("ingestion", ["read", "write", "create_index", "manage"])):
            name, pw = "audit_" + kind, secrets.token_hex(24)
            admin.put("/_security/role/" + name, json={"cluster": ["monitor"], "indices": [
                {"names": [ns], "privileges": grants}]}).raise_for_status()
            admin.put("/_security/user/" + name, json={"password": pw, "roles": [name]}).raise_for_status()
            creds[kind] = pw
    httpx.put(qd_url + "/collections/" + ns, headers={"api-key": qd_key},
              json={"vectors": {"size": 384, "distance": "Cosine"}}, timeout=20).raise_for_status()
    exp = int(time.time()) + 3 * 86400
    tok = {a: jwt.encode({"exp": exp, "access": [{"collection": ns, "access": a}]}, qd_key, algorithm="HS256")
           for a in ("r", "rw")}
    store = SCRATCH / "live" / f"traffic-{run}.sqlite3"
    files = SCRATCH / "live" / f"files-{run}"
    files.mkdir(parents=True, exist_ok=True)
    s.update(
        pg_port=pg_port, es_port=es_port, qd_port=qd_port, namespace=ns,
        env={
            "APP_ENV": "development",
            "DATABASE_URL": f"postgresql+psycopg://audit:{pg_pw}@127.0.0.1:{pg_port}/mediflow_audit",
            "JWT_SECRET_KEY": secrets.token_hex(32),
            "BACKEND_CORS_ORIGINS": "http://127.0.0.1:3765",
            "ELASTICSEARCH_URL": es_url, "ELASTICSEARCH_INDEX": ns,
            "ELASTICSEARCH_USERNAME": "audit_query", "ELASTICSEARCH_PASSWORD": creds["query"],
            "ELASTICSEARCH_INGESTION_USERNAME": "audit_ingestion",
            "ELASTICSEARCH_INGESTION_PASSWORD": creds["ingestion"],
            "QDRANT_URL": qd_url, "QDRANT_COLLECTION": ns,
            "QDRANT_API_KEY": tok["r"], "QDRANT_INGESTION_API_KEY": tok["rw"],
            "RAG_SEPARATE_INGESTION_CREDENTIALS": "true",
            "TRAFFIC_CONTROLS_ENABLED": "true", "TRAFFIC_KEY_SECRET": secrets.token_hex(32),
            "TRAFFIC_STORE_PATH": store.as_posix(), "TRAFFIC_TRUSTED_PROXIES": "[]",
            # Hard audit budget enforced by the application's own controls.
            "PROVIDER_USER_CALLS_PER_DAY": "60", "PROVIDER_GLOBAL_CALLS_PER_DAY": "60",
            "PROVIDER_CONCURRENCY": "2", "PROVIDER_USER_CONCURRENCY": "1",
            "LLM_LIVE_TESTS": "false", "EVALUATION_LIVE": "false",
            "FILE_STORAGE_ROOT": files.as_posix(),
            "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1",
        },
        es_admin=es_pw, qd_key=qd_key,
    )
    STATE.write_text(json.dumps(s, indent=2))
    print(json.dumps({"run_id": run, "pg_port": pg_port, "es_port": es_port, "qd_port": qd_port,
                      "namespace": ns}))


def down() -> None:
    s = json.loads(STATE.read_text())
    run = s["run_id"]
    for name, cid in s["containers"].items():
        info = json.loads(docker("inspect", cid))[0]
        lab = info["Config"]["Labels"]
        if lab.get("com.mediflow.purpose") != PURPOSE or lab.get("com.mediflow.audit-run") != run:
            raise RuntimeError(f"refusing to remove {name}: label mismatch")
        docker("rm", "--force", cid)
    for vol in s["volumes"]:
        info = json.loads(docker("volume", "inspect", vol))[0]
        if (info.get("Labels") or {}).get("com.mediflow.audit-run") != run:
            raise RuntimeError("volume label mismatch")
        docker("volume", "rm", vol)
    STATE.rename(STATE.with_suffix(f".removed-{run}.json"))
    print(json.dumps({"removed_run": run}))


def env() -> None:
    s = json.loads(STATE.read_text())
    for k, v in s["env"].items():
        print(f"export {k}='{v}'")


if __name__ == "__main__":
    {"up": up, "down": down, "env": env}[sys.argv[1]]()
