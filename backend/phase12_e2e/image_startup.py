"""Start actual production images against only a new receipt-bound synthetic database."""

from __future__ import annotations

import argparse
import json
import secrets
import subprocess
import sys
import time
from pathlib import Path

from sqlalchemy.engine import make_url

from phase12_e2e.ephemeral_environment import PURPOSE, ROOT, EphemeralEnvironment

#: The DML-only login a production API must use (AUD-039).
APP_ROLE = "mediflow_app"


def run_deploy_steps(environment: EphemeralEnvironment, owner_url: str) -> str:
    """Run the owner-side deploy steps a production API now requires.

    In staging/production the API refuses to start as a superuser or table
    owner (AUD-039) and no longer creates checkpoint tables itself (AUD-047),
    so, as in a real deploy, the owner login creates the checkpoint tables
    and the least-privilege login. Returns that login's generated password.
    """
    password = secrets.token_hex(32)
    deploy_environment = dict(
        environment.environment,
        DATABASE_URL=owner_url,
        MIGRATION_DATABASE_URL=owner_url,
        MEDIFLOW_APP_DB_PASSWORD=password,
    )
    with (environment.evidence / "deploy-steps.log").open("w", encoding="utf-8") as log:
        for command in (
            ["app.db.setup_checkpoints"],
            ["app.db.provision_roles", "--role", APP_ROLE],
        ):
            subprocess.run(
                [sys.executable, "-m", *command],
                cwd=ROOT,
                env=deploy_environment,
                stdout=log,
                stderr=subprocess.STDOUT,
                check=True,
                timeout=180,
            )
    return password


def verify(backend: str, frontend: str, evidence: Path) -> None:
    """Use a new internal network, blank provider key and generated test secrets."""
    environment = EphemeralEnvironment(evidence)
    network = "mediflow-stage2-" + environment.run_id + "-startup"
    network_id = None
    containers: list[str] = []
    try:
        environment.create()
        environment.initialize()
        network_id = environment.docker(
            "network",
            "create",
            "--internal",
            "--label",
            f"com.mediflow.purpose={PURPOSE}",
            "--label",
            f"com.mediflow.engineering-run={environment.run_id}",
            network,
        ).strip()
        environment.docker("network", "connect", network_id, environment.container_id)
        # Application tables and the API's checkpoint tables both live in public.
        owner_url = (
            make_url(environment.environment["DATABASE_URL"])
            .set(query={})
            .render_as_string(hide_password=False)
        )
        app_password = run_deploy_steps(environment, owner_url)
        environment.environment.update(
            APP_ENV="production",
            TRAFFIC_CONTROLS_ENABLED="true",
            TRAFFIC_KEY_SECRET=secrets.token_hex(32),
            TRAFFIC_STORE_PATH="/var/lib/mediflow/traffic-control.sqlite3",
            FILE_STORAGE_ROOT="/var/lib/mediflow/files",
            DATABASE_URL=make_url(owner_url)
            .set(
                username=APP_ROLE,
                password=app_password,
                host=environment.name,
                port=5432,
            )
            .render_as_string(hide_password=False),
        )
        options = []
        for key in (
            "APP_ENV",
            "DATABASE_URL",
            "JWT_SECRET_KEY",
            "TRAFFIC_CONTROLS_ENABLED",
            "TRAFFIC_KEY_SECRET",
            "TRAFFIC_STORE_PATH",
            "FILE_STORAGE_ROOT",
            "LLM_API_KEY",
            "HF_HUB_OFFLINE",
            "TRANSFORMERS_OFFLINE",
            "ELASTICSEARCH_URL",
            "QDRANT_URL",
        ):
            options.extend(("-e", key))
        api = environment.docker(
            "run",
            "-d",
            "--network",
            network_id,
            "--read-only",
            "--memory=1536m",
            "--label",
            f"com.mediflow.purpose={PURPOSE}",
            "--label",
            f"com.mediflow.engineering-run={environment.run_id}",
            "--tmpfs",
            "/tmp:rw,mode=1777",
            "--tmpfs",
            "/var/lib/mediflow:rw,uid=10001,gid=10001,mode=0700",
            *options,
            backend,
        ).strip()
        containers.append(api)
        browser = environment.docker(
            "run",
            "-d",
            "--network=none",
            "--read-only",
            "--memory=512m",
            "--label",
            f"com.mediflow.purpose={PURPOSE}",
            "--label",
            f"com.mediflow.engineering-run={environment.run_id}",
            "--tmpfs",
            "/tmp:rw,mode=1777",
            frontend,
        ).strip()
        containers.append(browser)
        probes = {
            "backend": (
                api,
                [
                    "python",
                    "-c",
                    "import json,urllib.request; "
                    "url='http://127.0.0.1:8000/api/v1/ready'; "
                    "d=json.load(urllib.request.urlopen(url,timeout=3)); "
                    "assert d['database']=='ready' and d['usage_controls']=='ready'; "
                    "print(json.dumps(d))",
                ],
            ),
            "frontend": (
                browser,
                [
                    "node",
                    "-e",
                    "fetch('http://127.0.0.1:3000/login').then(r=>{"
                    "if(!r.ok)process.exit(1); console.log(r.status)}).catch(()=>process.exit(1))",
                ],
            ),
        }
        results = {}
        for role, (container, command) in probes.items():
            for _ in range(60):
                try:
                    results[role] = environment.docker("exec", container, *command).strip()
                    break
                except (RuntimeError, subprocess.TimeoutExpired):
                    time.sleep(2)
            else:
                raise RuntimeError("Actual image failed its startup/readiness probe")
        (environment.evidence / "startup.json").write_text(
            json.dumps(
                {
                    "status": "PASS",
                    "backend_image": backend,
                    "frontend_image": frontend,
                    "probes": results,
                    "api_database_role": APP_ROLE,
                    "real_provider_calls": 0,
                    "provider_key_supplied": False,
                    "backend_network_internal": True,
                    "frontend_network": "none",
                    "persistent_mounts": False,
                    "host_ports_published": False,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
    finally:
        for container in reversed(containers):
            info = json.loads(environment.docker("inspect", container))[0]
            if info["Config"]["Labels"].get(
                "com.mediflow.engineering-run"
            ) != environment.run_id or any(m["Type"] in {"bind", "volume"} for m in info["Mounts"]):
                raise RuntimeError("Startup cleanup refused changed resource identity")
            environment.docker("rm", "--force", container)
        environment.cleanup()
        if network_id:
            data = json.loads(environment.docker("network", "inspect", network_id))[0]
            if (
                data["Labels"].get("com.mediflow.engineering-run") != environment.run_id
                or data["Containers"]
            ):
                raise RuntimeError("Startup network cleanup refused changed ownership")
            environment.docker("network", "rm", network_id)


def main() -> None:
    """Accept image references explicitly; failures remain nonzero."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", required=True)
    parser.add_argument("--frontend", required=True)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    args = parser.parse_args()
    verify(args.backend, args.frontend, args.evidence_dir)


if __name__ == "__main__":
    main()
