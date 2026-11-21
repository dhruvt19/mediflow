"""Fetch anonymous public, revision-locked safetensors and verify every blob."""

from __future__ import annotations

import argparse
import hashlib
import json
import tempfile
from pathlib import Path


def private_model_path(candidate: Path) -> Path:
    """Only write within a provisioner's newly owned temporary directory."""
    resolved = candidate.resolve()
    temporary = Path(tempfile.gettempdir()).resolve()
    if not resolved.is_relative_to(temporary):
        raise ValueError("Model output must be inside the owned temporary workspace")
    parts = resolved.relative_to(temporary).parts
    if len(parts) < 2 or not parts[0].startswith("mediflow-stage2-"):
        raise ValueError("Model output must belong to an acceptance provisioner")
    if candidate.is_symlink() or resolved.exists():
        raise ValueError("Model preparation requires a new output path")
    return resolved


def integrity_report_path(candidate: Path) -> Path:
    """Keep public model receipts inside declared engineering evidence roots."""
    resolved = candidate.resolve()
    root = Path(__file__).resolve().parents[2]
    allowed = (root / "reports/ci", root / "audit/stage-2")
    if root == Path("/workspace"):
        allowed += (Path("/evidence"),)
    if not any(resolved.is_relative_to(folder) for folder in allowed):
        raise ValueError("Model receipt must remain inside an engineering evidence directory")
    if candidate.is_symlink() or resolved.exists() or resolved.suffix != ".json":
        raise ValueError("Model receipt requires a new JSON output path")
    return resolved


def prepare(destination: Path, evidence: Path) -> dict[str, str]:
    """Never use a developer token, mutable model revision or unverified cache."""
    from huggingface_hub import snapshot_download

    destination = private_model_path(destination)
    evidence = integrity_report_path(evidence)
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
    with evidence.open("x", encoding="utf-8") as receipt:
        receipt.write(json.dumps({"status": "PASS", "models": results}, indent=2))
    return paths


def main() -> None:
    """Write paths only to the caller's private local receipt."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--paths", type=Path, required=True)
    args = parser.parse_args()
    args.paths = private_model_path(args.paths)
    paths = prepare(args.destination, args.evidence)
    with args.paths.open("x", encoding="utf-8") as receipt:
        receipt.write(json.dumps(paths))


if __name__ == "__main__":
    main()
