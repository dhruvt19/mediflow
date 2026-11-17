"""Restore the verified damaged-state archive to a fresh inspection volume only."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path


def main() -> None:
    evidence = Path(__file__).resolve().parents[2] / "audit/2026-11-02/evidence"
    manifest = json.loads((evidence / "mf45-cold-snapshot.json").read_text())
    archive = Path(manifest["archive"])
    with archive.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest != manifest["sha256"]:
        raise RuntimeError("Snapshot checksum mismatch")
    container = "mediflow-damaged-inspection-20261102"
    volume = "mediflow_damaged_inspection_20261102"
    for kind, name in (("container", container), ("volume", volume)):
        if subprocess.run(["docker", kind, "inspect", name], capture_output=True).returncode == 0:
            raise RuntimeError("Inspection destination already exists; refusing overwrite")
    subprocess.run(
        [
            "docker",
            "volume",
            "create",
            "--label",
            "com.mediflow.purpose=frozen-snapshot-inspection",
            volume,
        ],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "--read-only",
            "--mount",
            f"type=bind,src={archive.parent.as_posix()},dst=/backup,readonly",
            "--mount",
            f"type=volume,src={volume},dst=/restore",
            "--entrypoint",
            "tar",
            manifest["source_image"],
            "-xzf",
            f"/backup/{archive.name}",
            "-C",
            "/restore",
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
            container,
            "--label",
            "com.mediflow.purpose=frozen-snapshot-inspection",
            "-p",
            "127.0.0.1:5547:5432",
            "--mount",
            f"type=volume,src={volume},dst=/var/lib/postgresql/data",
            manifest["source_image"],
        ],
        check=True,
        capture_output=True,
    )
    result = {
        "container": container,
        "volume": volume,
        "port": 5547,
        "archive_sha256_verified": digest,
        "source_untouched": True,
    }
    (evidence / "mf45-snapshot-restore.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result))


if __name__ == "__main__":
    main()
