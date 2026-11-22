"""Remove private service receipts and redact generated test credentials before upload."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


def _sensitive_key(key: str) -> bool:
    """Recognize generated credentials without erasing token counts or record IDs."""
    lowered = key.lower().replace("-", "_")
    return lowered in {
        "password",
        "secret",
        "token",
        "api_key",
        "access_token",
        "refresh_token",
        "authorization",
        "proxy_authorization",
        "cookie",
        "set_cookie",
        "x_api_key",
    } or lowered.endswith(
        (
            "_password",
            "_secret",
            "_secret_key",
            "_token",
            "_api_key",
            "_query_key",
            "_admin_key",
            "_signing_key",
        )
    )


def _credential_values(value: object) -> set[str]:
    """Extract exact generated values from structured private receipts."""
    values: set[str] = set()
    if isinstance(value, dict):
        for key, item in value.items():
            if _sensitive_key(key) and isinstance(item, str):
                values.add(item)
            values.update(_credential_values(item))
    elif isinstance(value, list):
        for item in value:
            values.update(_credential_values(item))
    return values


def _redact_text(text: str, secrets: set[str]) -> str:
    """Redact decoded strings; serialization is handled separately for JSON."""
    for secret in sorted(secrets, key=len, reverse=True):
        if len(secret) >= 8:
            text = text.replace(secret, "[REDACTED]")
    replacement = r"\1[REDACTED]"
    text = re.sub(r"(postgres(?:ql)?(?:\+psycopg)?://)[^\s'\"<>]+", replacement, text)
    text = re.sub(r"(?i)(authorization[\s'\":=]+(?:bearer|apikey)\s+)[\w.=/+-]+", replacement, text)
    return re.sub(
        r"""(?i)((?:access_token|refresh_token|api_key|password|jwt_secret_key|traffic_key_secret)["']?\s*[:=]\s*["'])[^"'\r\n]+""",
        replacement,
        text,
    )


def _redact_json(value: object, secrets: set[str]) -> object:
    """Preserve JSON escaping, numeric metrics and structure while hiding credentials."""
    if isinstance(value, dict):
        return {
            key: "[REDACTED]"
            if _sensitive_key(key) and isinstance(item, str) and item
            else _redact_json(item, secrets)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_redact_json(item, secrets) for item in value]
    return _redact_text(value, secrets) if isinstance(value, str) else value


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
            if path.suffix == ".json":
                secrets.update(_credential_values(json.loads(text)))
            else:
                for line in text.splitlines():
                    key, separator, value = line.partition("=")
                    if separator and _sensitive_key(key.strip()):
                        secrets.add(value.strip().strip("\"'"))
    for path in private:
        path.unlink()
    changed = 0
    for path in root.rglob("*"):
        if not path.is_file() or path.suffix not in {".json", ".xml", ".log", ".txt", ".md"}:
            continue
        original = path.read_text(encoding="utf-8", errors="strict")
        if path.suffix == ".json":
            value = json.loads(original)
            redacted = _redact_json(value, secrets)
            text = json.dumps(redacted, indent=2) + "\n" if redacted != value else original
            json.loads(text)
        else:
            text = _redact_text(original, secrets)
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
