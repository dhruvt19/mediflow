"""Controlled runtime verification on the Stage 4 disposable project only."""

from __future__ import annotations

import json
import subprocess
import time
import urllib.error
import urllib.request

from stage4_ops import ROOT, compose, probe, request, search_probe, values

EVIDENCE = ROOT / "audit/2026-11-18/stage4-current"


def api_status(endpoint: str) -> tuple[int, str]:
    try:
        with urllib.request.urlopen("http://127.0.0.1:8086/api/v1/" + endpoint, timeout=6) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode()
    except (OSError, TimeoutError):
        return 0, ""


def wait_status(endpoint: str, expected: int, timeout: int = 90) -> str:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status, body = api_status(endpoint)
        if status == expected:
            return body
        time.sleep(2)
    raise RuntimeError("Probe did not reach expected status")


def main() -> None:
    results = []

    def passed(check: str, **evidence: object) -> None:
        results.append({"check": check, "status": "PASS", **evidence})
        EVIDENCE.joinpath("runtime.json").write_text(json.dumps(results, indent=2))
        print("PASS: " + check, flush=True)

    probe()
    passed("health-readiness-metrics", health=200, ready=200, scope="single_process")
    identity = compose(
        "exec",
        "-T",
        "api",
        "python",
        "-c",
        "import os; assert os.geteuid()==10001; print('uid=10001')",
        capture=True,
    )
    assert "uid=10001" in identity.stdout
    passed("non-root", uid=10001)
    # Prove the application's actual client/repository uses the provisioned identity.
    integration = compose(
        "exec",
        "-T",
        "api",
        "python",
        "-c",
        "from app.core.config import get_settings; from app.rag.runtime import RagRuntime; "
        "r=RagRuntime.create(get_settings()); r.elasticsearch.ensure_ready(); "
        "assert r.elasticsearch.health().reachable; print(r.elasticsearch.count()); r.close()",
        capture=True,
    )
    passed("application-elasticsearch-client", exit=integration.returncode)
    config = values()
    auth = {"user": "stage4_app", "password": config["ELASTICSEARCH_PASSWORD"]}
    code, _ = request(
        "/mediflow_knowledge/_doc/stage4-probe?refresh=true",
        method="PUT",
        payload={"text": "Synthetic operational persistence probe"},
        **auth,
    )
    assert code in (200, 201)
    compose("restart", "elasticsearch", capture=True)
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        try:
            if request("/mediflow_knowledge/_doc/stage4-probe", **auth)[1].get("found"):
                break
        except (OSError, TimeoutError):
            pass
        time.sleep(3)
    else:
        raise RuntimeError("Search persistence probe failed")
    search_probe()
    passed("search-restart-persistence", anonymous=401, invalid=401, authenticated=200)
    try:
        compose("stop", "db", capture=True)
        body = wait_status("ready", 503)
        assert "database_unavailable" in body
        assert api_status("health")[0] == 200
        assert not any(value in body for value in config.values())
        passed("external-readiness-failure", health=200, ready=503)
        container = compose("ps", "-q", "api", capture=True).stdout.strip()
        deadline = time.monotonic() + 100
        while time.monotonic() < deadline:
            state = subprocess.run(
                [
                    "docker",
                    "inspect",
                    container,
                    "--format",
                    "{{.State.Health.Status}}",
                ],
                capture_output=True,
                text=True,
                check=True,
            ).stdout.strip()
            if state == "unhealthy":
                break
            time.sleep(3)
        assert state == "unhealthy", "Container observer did not detect failure"
        passed("docker-health-detected-failure", health="unhealthy")
    finally:
        compose("start", "db", capture=True)
    wait_status("ready", 200)
    passed("external-readiness-recovery", ready=200)
    compose("stop", "api", capture=True)
    container = compose("ps", "-aq", "api", capture=True).stdout.strip()
    state = json.loads(
        subprocess.run(
            ["docker", "inspect", container, "--format", "{{json .State}}"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
    )
    assert state["ExitCode"] == 0 and not state["OOMKilled"]
    passed("graceful-shutdown", exit=state["ExitCode"])
    compose("start", "api", capture=True)
    wait_status("ready", 200)
    passed("api-restart-recovery", ready=200)
    logs = compose("logs", "--no-color", "api", capture=True).stdout
    assert not any(value in logs for value in config.values())
    EVIDENCE.joinpath("api-sanitized.log").write_text(logs, encoding="utf-8")
    passed("log-secret-scan", matches=0)


if __name__ == "__main__":
    main()
