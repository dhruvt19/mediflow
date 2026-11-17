"""Cold-snapshot the damaged volume without mounting it writable or initializing it."""

from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path


def main() -> None:
    info = json.loads(
        subprocess.check_output(["docker", "inspect", "mediflow-phase12-test-pg"], text=True)
    )[0]
    volume = next(m for m in info["Mounts"] if m["Destination"] == "/var/lib/postgresql/data")
    if volume["Name"] != "mediflow_phase12_test_data":
        raise RuntimeError("Unexpected source volume")
    if info["State"]["Running"]:
        raise RuntimeError("Source must be stopped for a consistent cold snapshot")
    root = (
        Path.home() / ".codex" / "mediflow-backups" / datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    )
    root.mkdir(parents=True, exist_ok=False)
    filename = "damaged-phase12-volume.tar.gz"
    common = [
        "docker",
        "run",
        "--rm",
        "--network",
        "none",
        "--read-only",
        "--mount",
        f"type=volume,src={volume['Name']},dst=/source,readonly",
        "--mount",
        f"type=bind,src={root.as_posix()},dst=/backup",
        "--entrypoint",
        "tar",
        info["Image"],
    ]
    subprocess.run(
        common + ["-czf", f"/backup/{filename}", "-C", "/source", "."],
        check=True,
        capture_output=True,
    )
    listing = subprocess.check_output(common + ["-tzf", f"/backup/{filename}"], text=True)
    if "./PG_VERSION" not in listing or "./global/pg_control" not in listing:
        raise RuntimeError("Snapshot does not contain required cluster files")
    archive = root / filename
    digest = hashlib.sha256()
    with archive.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    manifest = {
        "source_volume": volume["Name"],
        "source_container_id": info["Id"],
        "source_image": info["Image"],
        "source_stopped": True,
        "archive": str(archive),
        "bytes": archive.stat().st_size,
        "sha256": digest.hexdigest(),
        "archive_entries": len(listing.splitlines()),
        "tar_readback": "passed",
        "contains_missing_tables": False,
        "purpose": "Preserve damaged state; not a pre-loss recovery backup",
    }
    (root / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
