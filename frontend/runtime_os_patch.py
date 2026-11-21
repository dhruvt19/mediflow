"""Assemble an authenticated Debian security update for the minimal runtime image."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path


def main() -> None:
    """Copy real package payload and matching metadata; never relabel old libraries."""
    work = Path.cwd()
    lock = json.loads((work / "runtime-os-lock.json").read_text(encoding="utf-8"))
    package, version, architecture = (lock[key] for key in ("package", "version", "architecture"))
    machine = subprocess.check_output(["dpkg", "--print-architecture"], text=True).strip()
    if machine != architecture:
        raise ValueError("The reviewed runtime security patch currently supports Linux amd64 only")
    subprocess.run(["apt-get", "download", f"{package}:{architecture}={version}"], check=True)
    archives = list(work.glob("*.deb"))
    if len(archives) != 1:
        raise ValueError("Exactly one reviewed security update is required")
    archive = archives[0]
    if hashlib.sha256(archive.read_bytes()).hexdigest() != lock["sha256"]:
        raise ValueError("Runtime security package checksum mismatch")
    payload, control, status = (work / name for name in ("root", "control", "status.d"))
    status.mkdir()
    subprocess.run(["dpkg-deb", "--extract", str(archive), str(payload)], check=True)
    subprocess.run(["dpkg-deb", "--control", str(archive), str(control)], check=True)
    metadata = (control / "control").read_text(encoding="utf-8")
    for key, expected in (
        ("Package", package),
        ("Version", version),
        ("Architecture", architecture),
    ):
        if f"{key}: {expected}" not in metadata.splitlines():
            raise ValueError("Runtime security package identity mismatch")
    old_files = {
        line.split(maxsplit=1)[1] for line in (work / "original.md5sums").read_text().splitlines()
    }
    new_files = {
        line.split(maxsplit=1)[1] for line in (control / "md5sums").read_text().splitlines()
    }
    if old_files - new_files:
        raise ValueError("Package update removes files; explicit runtime removal review required")
    (status / package).write_text(metadata + "Status: install ok installed\n", encoding="utf-8")
    shutil.copyfile(control / "md5sums", status / (package + ".md5sums"))
    (work / "provenance.json").write_text(
        json.dumps(
            {
                "status": "PASS",
                "package": package,
                "version": version,
                "architecture": architecture,
                "sha256": lock["sha256"],
                "original_package_files_all_replaced": True,
                "authenticated_apt_metadata_and_pinned_payload": True,
            },
            indent=2,
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
