"""Own authenticated, memory-backed search/vector services for acceptance."""

from __future__ import annotations

import json
import secrets
import socket
import time
from pathlib import Path
from typing import Protocol

import httpx
import jwt

ELASTICSEARCH_IMAGE = (
    "docker.elastic.co/elasticsearch/elasticsearch@sha256:"
    "bbac63ecd50e9263565fbb616172a5287d5f99e486d76453e81e32cafcba3838"
)
QDRANT_IMAGE = (
    "qdrant/qdrant@sha256:12364fe851b9f17356fc88189fc06d1b521262e04659ec7345975b00c9246a10"
)


class DockerCommand(Protocol):
    """Inject the provisioner's bounded Docker transport without global state."""

    def __call__(self, *arguments: str) -> str: ...


def ephemeral_port() -> int:
    """Find an available IANA dynamic-range port, including on customized Windows."""
    for _ in range(64):
        port = 49152 + secrets.randbelow(65536 - 49152)
        with socket.socket() as listener:
            try:
                listener.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    raise RuntimeError("No available private high port found for the owned test service")


class EphemeralRag:
    """Provision exact-run identities and refuse cleanup of substituted resources."""

    def __init__(
        self, run_id: str, docker: DockerCommand, environment: dict[str, str], evidence: Path
    ) -> None:
        self.run_id = run_id
        self.docker = docker
        self.environment = environment
        self.evidence = evidence
        self.containers: dict[str, str] = {}
        self.namespace = "mediflow_test_" + run_id

    def start(self) -> None:
        """No private source service or existing index/collection is attached."""
        env = self.environment
        env.update(
            ELASTIC_PASSWORD=secrets.token_hex(32), QDRANT__SERVICE__API_KEY=secrets.token_hex(32)
        )
        es_port, qd_port = ephemeral_port(), ephemeral_port()
        labels = [
            "--label",
            "com.mediflow.purpose=stage2-ephemeral",
            "--label",
            "com.mediflow.engineering-run=" + self.run_id,
        ]
        es_name = f"mediflow-stage2-{self.run_id}-es"
        self.containers[es_name] = self.docker(
            "run",
            "-d",
            "--name",
            es_name,
            *labels,
            "--memory",
            "1536m",
            "--tmpfs",
            "/usr/share/elasticsearch/data:rw,uid=1000,gid=0,mode=0750,size=256m",
            "-e",
            "ELASTIC_PASSWORD",
            "-e",
            "discovery.type=single-node",
            "-e",
            "xpack.security.enabled=true",
            "-e",
            "xpack.security.http.ssl.enabled=false",
            "-e",
            "xpack.ml.enabled=false",
            "-e",
            "ingest.geoip.downloader.enabled=false",
            "-e",
            "ES_JAVA_OPTS=-Xms512m -Xmx512m",
            "-p",
            f"127.0.0.1:{es_port}:9200",
            ELASTICSEARCH_IMAGE,
        ).strip()
        qd_name = f"mediflow-stage2-{self.run_id}-qdrant"
        self.containers[qd_name] = self.docker(
            "run",
            "-d",
            "--name",
            qd_name,
            *labels,
            "--memory",
            "512m",
            "--tmpfs",
            "/qdrant/storage:rw,mode=0755,size=128m",
            "-e",
            "QDRANT__SERVICE__API_KEY",
            "-e",
            "QDRANT__SERVICE__JWT_RBAC=true",
            "-p",
            f"127.0.0.1:{qd_port}:6333",
            QDRANT_IMAGE,
        ).strip()
        env.update(
            ELASTICSEARCH_URL=f"http://127.0.0.1:{es_port}",
            QDRANT_URL=f"http://127.0.0.1:{qd_port}",
            ELASTICSEARCH_INDEX=self.namespace,
            QDRANT_COLLECTION=self.namespace,
        )
        self._ready()
        self._identities()
        self.evidence.joinpath("rag-resources.json").write_text(
            json.dumps(
                {
                    "run_id": self.run_id,
                    "containers": self.containers,
                    "namespace": self.namespace,
                    "elasticsearch_image": ELASTICSEARCH_IMAGE,
                    "qdrant_image": QDRANT_IMAGE,
                    "auth_required": True,
                    "persistence": "owned tmpfs only",
                },
                indent=2,
            ),
            encoding="utf-8",
        )

    def _ready(self) -> None:
        """Fail if either authenticated service is unavailable; never skip tests."""
        env = self.environment
        for _ in range(120):
            try:
                es = httpx.get(
                    env["ELASTICSEARCH_URL"] + "/_cluster/health",
                    auth=("elastic", env["ELASTIC_PASSWORD"]),
                    timeout=2,
                )
                qd = httpx.get(
                    env["QDRANT_URL"] + "/collections",
                    headers={"api-key": env["QDRANT__SERVICE__API_KEY"]},
                    timeout=2,
                )
                if es.status_code == 200 and qd.status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(2)
        raise RuntimeError("Required fresh search/vector services did not become ready")

    def _identities(self) -> None:
        """Separate query, ingestion and operator privileges on this run's corpus."""
        env = self.environment
        with httpx.Client(
            base_url=env["ELASTICSEARCH_URL"], auth=("elastic", env["ELASTIC_PASSWORD"]), timeout=20
        ) as admin:
            for kind, grants in (
                ("query", ["read", "view_index_metadata"]),
                ("ingestion", ["read", "write", "create_index", "manage"]),
                ("tests", ["read", "write", "create_index", "manage"]),
            ):
                name = "stage2_" + kind
                password = secrets.token_hex(32)
                role = {
                    "cluster": ["monitor"],
                    "indices": [
                        {
                            "names": ["mediflow_test_*"] if kind == "tests" else [self.namespace],
                            "privileges": grants,
                        }
                    ],
                }
                admin.put("/_security/role/" + name, json=role).raise_for_status()
                admin.put(
                    "/_security/user/" + name, json={"password": password, "roles": [name]}
                ).raise_for_status()
                if kind == "query":
                    env.update(ELASTICSEARCH_USERNAME=name, ELASTICSEARCH_PASSWORD=password)
                elif kind == "ingestion":
                    env.update(
                        ELASTICSEARCH_INGESTION_USERNAME=name,
                        ELASTICSEARCH_INGESTION_PASSWORD=password,
                    )
                else:
                    env.update(STAGE2_ES_TEST_USER=name, STAGE2_ES_TEST_PASSWORD=password)
        key = env["QDRANT__SERVICE__API_KEY"]
        response = httpx.put(
            env["QDRANT_URL"] + "/collections/" + self.namespace,
            headers={"api-key": key},
            json={"vectors": {"size": 384, "distance": "Cosine"}},
            timeout=20,
        )
        response.raise_for_status()
        for field, access in (("QDRANT_API_KEY", "r"), ("QDRANT_INGESTION_API_KEY", "rw")):
            env[field] = jwt.encode(
                {
                    "exp": int(time.time()) + 3600,
                    "access": [{"collection": self.namespace, "access": access}],
                },
                key,
                algorithm="HS256",
            )
        env.update(QDRANT_TEST_SIGNING_KEY=key, RAG_SEPARATE_INGESTION_CREDENTIALS="true")

    def cleanup(self) -> None:
        """Delete only new tmpfs fixtures after validating exact IDs and labels."""
        for name, identifier in reversed(self.containers.items()):
            info = json.loads(self.docker("inspect", name))[0]
            if (
                info["Id"] != identifier
                or info["Config"]["Labels"].get("com.mediflow.engineering-run") != self.run_id
                or info["Config"]["Labels"].get("com.mediflow.purpose") != "stage2-ephemeral"
                or any(m["Type"] in {"volume", "bind"} for m in info["Mounts"])
            ):
                raise RuntimeError("Fresh RAG cleanup ownership validation failed")
            self.docker("rm", "--force", identifier)
        self.evidence.joinpath("rag-cleanup.json").write_text(
            json.dumps(
                {
                    "status": "PASS",
                    "removed_owned_containers": len(self.containers),
                    "shared_resources_touched": False,
                }
            ),
            encoding="utf-8",
        )
