"""Remove private service receipts and redact generated test credentials before upload."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


def sanitize(root: Path) -> dict[str, int]:
    """Inspect receipts before removing them; never publish access-bearing receipts."""
    root = root.resolve(strict=True)
    secrets: set[str] = set()
    private: list[Path] = []
    for path in root.rglob("*"):
        if path.is_symlink():
            raise ValueError("Evidence symlinks are forbidden")
        if not path.is_file():
            continue
        if "receipt" in path.name or path.suffix == ".env":
            private.append(path)
            text = path.read_text(encoding="utf-8", errors="replace")
            secrets.update(
                re.findall(r'"(?:password|secret|token|api_key)"\s*:\s*"([^"]+)"', text, re.I)
            )
    for path in private:
        path.unlink()
    changed = 0
    for path in root.rglob("*"):
        if not path.is_file() or path.suffix not in {".json", ".xml", ".log", ".txt", ".md"}:
            continue
        original = path.read_text(encoding="utf-8", errors="strict")
        text = original
        for secret in sorted(secrets, key=len, reverse=True):
            if len(secret) >= 8:
                text = text.replace(secret, "[REDACTED]")
        text = re.sub(r"(postgres(?:ql)?(?:\+psycopg)?://)[^\s'\"<>]+", r"\1[REDACTED]", text)
        text = re.sub(
            r"(?i)(authorization[\s'\":=]+(?:bearer|apikey)\s+)[\w.=/+-]+", r"\1[REDACTED]", text
        )
        text = re.sub(
            r"""(?i)((?:access_token|refresh_token|api_key|password|jwt_secret_key|traffic_key_secret)["']?\s*[:=]\s*["'])[^"'\r\n]+""",
            r"\1[REDACTED]",
            text,
        )
        if text != original:
            path.write_text(text, encoding="utf-8")
            changed += 1
    return {"private_files_removed": len(private), "diagnostics_redacted": changed}


def main() -> None:
    """Sanitization failure stops artifact publication."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    print(json.dumps(sanitize(args.root)))


if __name__ == "__main__":
    main()
