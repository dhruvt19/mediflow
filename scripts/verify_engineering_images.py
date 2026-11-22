"""Verify runtime identity and dependency provenance inside the actual built images."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path

from engineering_workspace import EngineeringWorkspace


def docker(*arguments: str) -> str:
    """Fail on unsuccessful inspection or execution without echoing environments."""
    return subprocess.run(
        ["docker", *arguments], check=True, capture_output=True, text=True, timeout=180
    ).stdout.strip()


def verify(backend: str, frontend: str, head: str) -> dict:
    """Reject root runtimes, unexpected versions, GPU Torch and wrong source labels."""
    if not re.fullmatch(r"[0-9a-f]{40}", head):
        raise ValueError("An exact source revision is required")
    for reference in (backend, frontend):
        if not re.fullmatch(r"[a-z0-9][a-zA-Z0-9._/:@-]*", reference):
            raise ValueError(
                "Image references must not contain options, whitespace or shell syntax"
            )
    images = {}
    for role, tag in (("backend", backend), ("frontend", frontend)):
        data = json.loads(docker("image", "inspect", "--", tag))[0]
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", data["Id"]):
            raise ValueError("Runtime probes require an immutable local image identity")
        if data["Config"].get("User") in (None, "", "root", "0", "0:0"):
            raise ValueError("Application runtime must be nonroot")
        if (data["Config"].get("Labels") or {}).get("org.opencontainers.image.revision") != head:
            raise ValueError("Image source revision does not match")
        images[role] = {
            "id": data["Id"],
            "user": data["Config"]["User"],
            "declared_head_sha": head,
            "source_state": (data["Config"].get("Labels") or {}).get(
                "com.mediflow.source-state", "unverified"
            ),
        }
    code = (
        "import json,sys,torch,importlib.metadata as m; from pathlib import Path; "
        "print(json.dumps({'python':sys.version.split()[0], 'torch':torch.__version__, "
        "'cuda':torch.version.cuda,'packages':sorted((d.metadata['Name'],d.version) "
        "for d in m.distributions()), 'install_reports':{p.name:json.loads(p.read_text()) "
        "for p in Path('/app/provenance').glob('*.json')}}))"
    )
    backend_id = images["backend"]["id"]
    frontend_id = images["frontend"]["id"]
    runtime = json.loads(
        docker(
            "run",
            "--rm",
            "--pull=never",
            "--network=none",
            "--entrypoint=python",
            "--",
            backend_id,
            "-c",
            code,
        )
    )
    if (
        runtime["python"] != "3.12.16"
        or runtime["torch"] != "2.15.0+cpu"
        or runtime["cuda"] is not None
    ):
        raise ValueError("Backend canonical runtime does not match")
    if len(runtime["install_reports"]) != 4:
        raise ValueError("Complete dependency installation provenance is required")
    names = [re.sub(r"[-_.]+", "-", package[0]).lower() for package in runtime["packages"]]
    if len(names) != len(set(names)):
        raise ValueError("Duplicate installed distribution metadata invalidates provenance")
    docker(
        "run",
        "--rm",
        "--pull=never",
        "--network=none",
        "--entrypoint=python",
        "--",
        backend_id,
        "-m",
        "pip",
        "check",
    )
    images["backend"]["runtime"] = runtime
    frontend_code = (
        "const fs=require('fs'),crypto=require('crypto'); console.log(JSON.stringify({"
        "node:process.version,binary_sha256:crypto.createHash('sha256').update("
        "fs.readFileSync(process.execPath)).digest('hex'),versions:process.versions,"
        "os_patch:JSON.parse(fs.readFileSync('/app/provenance/runtime-os.json','utf8'))}));"
    )
    frontend_runtime = json.loads(
        docker(
            "run",
            "--rm",
            "--pull=never",
            "--network=none",
            "--entrypoint=node",
            "--",
            frontend_id,
            "-e",
            frontend_code,
        )
    )
    if frontend_runtime["node"] != "v22.23.5":
        raise ValueError("Frontend canonical runtime does not match")
    lock = json.loads(
        (Path(__file__).resolve().parents[1] / "frontend/runtime-os-lock.json").read_text()
    )
    if any(
        frontend_runtime["os_patch"].get(key) != lock[key]
        for key in ("package", "version", "architecture", "sha256")
    ):
        raise ValueError("Frontend authenticated runtime security update does not match")
    backend_libc = docker(
        "run",
        "--rm",
        "--pull=never",
        "--network=none",
        "--entrypoint=dpkg-query",
        "--",
        backend_id,
        "-W",
        "-f=${Version}",
        "libc6",
    )
    if backend_libc != lock["version"]:
        raise ValueError("Backend runtime libc security update does not match")
    images["backend"]["libc6"] = backend_libc
    images["frontend"]["runtime"] = frontend_runtime
    committed = all(entry["source_state"] == "committed" for entry in images.values())
    if committed:
        root = Path(__file__).resolve().parents[1]
        actual_head = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=root, text=True
        ).strip()
        clean = subprocess.run(["git", "diff", "--quiet", "HEAD", "--"], cwd=root, check=False)
        if actual_head != head or clean.returncode != 0:
            raise ValueError("Committed image source identity requires the exact clean checkout")
    return {
        "status": "PASS",
        "images": images,
        "startup_health_verified": False,
        "source_revision_certified": committed,
    }


def main() -> None:
    """Write evidence only after every required identity check passes."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", required=True)
    parser.add_argument("--frontend", required=True)
    parser.add_argument("--head", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    args.output = EngineeringWorkspace().new_report(args.output)
    result = verify(args.backend, args.frontend, args.head)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({"status": result["status"], "output": str(args.output)}))


if __name__ == "__main__":
    main()
