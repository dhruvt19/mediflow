"""Install checksum-verified public verification tools into an owned directory."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path


def install(destination: Path, selected: str | None = None) -> None:
    """Accept only the reviewed upstream release archive for this platform."""
    platform = "windows" if os.name == "nt" else "linux"
    lock = json.loads(Path(__file__).with_name("tool-lock.json").read_text(encoding="utf-8"))
    if destination.exists() and any(destination.iterdir()):
        raise ValueError("Choose a fresh empty tool directory; existing files must be preserved")
    destination.mkdir(parents=True, exist_ok=True)
    for name, tool in lock.items():
        if selected is not None and name != selected:
            continue
        source = tool[platform]
        with tempfile.TemporaryDirectory(prefix="mediflow-tool-") as directory:
            archive = Path(directory) / (name + (".zip" if platform == "windows" else ".tar.gz"))
            urllib.request.urlretrieve(source["url"], archive)
            if hashlib.sha256(archive.read_bytes()).hexdigest() != source["sha256"]:
                raise ValueError("Verification tool archive checksum mismatch")
            if platform == "windows":
                with zipfile.ZipFile(archive) as bundle:
                    if any(
                        Path(n).is_absolute() or ".." in Path(n).parts for n in bundle.namelist()
                    ):
                        raise ValueError("Invalid verification tool archive path")
                    bundle.extractall(destination)
            else:
                with tarfile.open(archive) as bundle:
                    bundle.extractall(destination, filter="data")
        if source.get("binary_sha256"):
            executable = destination / (name + (".exe" if platform == "windows" else ""))
            with executable.open("rb") as stream:
                actual = hashlib.file_digest(stream, "sha256").hexdigest()
            if actual != source["binary_sha256"]:
                raise ValueError("Installed verification executable checksum mismatch")
        print(json.dumps({"tool": name, "version": tool["version"], "integrity": "PASS"}))


def main() -> None:
    """Never install system-wide or execute an unverified downloaded script."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--tool", choices=("trivy", "actionlint"))
    args = parser.parse_args()
    install(args.destination.resolve(), args.tool)


if __name__ == "__main__":
    main()
