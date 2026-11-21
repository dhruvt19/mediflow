"""Fetch anonymous public, revision-locked safetensors and verify every blob."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def prepare(destination: Path, evidence: Path) -> dict[str, str]:
    """Never use a developer token, mutable model revision or unverified cache."""
    from huggingface_hub import snapshot_download

    lock = json.loads(Path(__file__).with_name("model-lock.json").read_text(encoding="utf-8"))
    paths: dict[str, str] = {}
    results = []
    for role, model in lock["models"].items():
        target = destination / model["repository"].replace("/", "--")
        snapshot_download(
            model["repository"],
            revision=model["revision"],
            local_dir=target,
            allow_patterns=[entry["path"] for entry in model["files"]],
            token=False,
            max_workers=2,
        )
        for entry in model["files"]:
            data = (target / entry["path"]).read_bytes()
            if len(data) != entry["bytes"]:
                raise ValueError("Public model artifact size does not match its lock")
            if entry["sha256"]:
                correct = hashlib.sha256(data).hexdigest() == entry["sha256"]
            else:
                blob = b"blob " + str(len(data)).encode("ascii") + b"\0" + data
                correct = (
                    hashlib.sha1(blob, usedforsecurity=False).hexdigest() == entry["git_blob_sha1"]
                )
            if not correct:
                raise ValueError("Public model artifact checksum mismatch")
        paths[role] = str(target.resolve())
        results.append(
            {
                "role": role,
                "repository": model["repository"],
                "revision": model["revision"],
                "verified_files": len(model["files"]),
                "token_used": False,
                "weight_format": "safetensors",
            }
        )
    evidence.write_text(
        json.dumps({"status": "PASS", "models": results}, indent=2), encoding="utf-8"
    )
    return paths


def main() -> None:
    """Write paths only to the caller's private local receipt."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--paths", type=Path, required=True)
    args = parser.parse_args()
    paths = prepare(args.destination, args.evidence)
    args.paths.write_text(json.dumps(paths), encoding="utf-8")


if __name__ == "__main__":
    main()
