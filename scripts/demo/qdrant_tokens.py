"""Check or renew the app's two Qdrant access tokens. Never prints a key or a token.

Qdrant runs with JWT RBAC: the app holds a read-only search token and a read-write
ingestion token for its collection, signed with the Qdrant server key. By design
(Stage 1 policy) they expire seven days after issue, so they must be renewed weekly.

  status          read-only: hours left on each token, and whether Qdrant accepts the
                  search token. Prints one JSON line (used by check-demo.ps1).
  renew           dry run: checks that the server key signed the current tokens.
  renew --apply   issues both tokens again with the same access scope and a new
                  seven-day expiry, checks that Qdrant accepts them, and only then
                  rewrites the two token lines of backend/.env (every other line is
                  kept byte for byte).

Run from the repository root, for example:
  backend\\.venv\\Scripts\\python.exe scripts\\demo\\qdrant_tokens.py renew --apply
Restart the API afterwards if it is running (stop-demo.ps1, then start-demo.ps1).
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP_ENV = ROOT / "backend" / ".env"
SERVER_ENV = ROOT / "secrets" / "stage1-qdrant.env"
SERVER_KEY = "QDRANT__SERVICE__API_KEY"
TOKENS = {"search": "QDRANT_API_KEY", "ingestion": "QDRANT_INGESTION_API_KEY"}
LIFETIME_SECONDS = 7 * 24 * 3600


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _read_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        name, sep, value = line.partition("=")
        if sep and not line.lstrip().startswith("#"):
            values[name.strip()] = value.strip().strip("\"'")
    return values


def _claims(token: str) -> dict | None:
    parts = token.split(".")
    if len(parts) != 3:
        return None
    try:
        return json.loads(_unb64(parts[1]))
    except ValueError:
        return None


def _hours_left(token: str) -> float | None:
    exp = (_claims(token) or {}).get("exp")
    return None if exp is None else round((float(exp) - time.time()) / 3600, 1)


def _sign(signing_input: str, key: bytes) -> str:
    return _b64(hmac.new(key, signing_input.encode("ascii"), hashlib.sha256).digest())


def _signed_by(token: str, key: bytes) -> bool:
    header, payload, signature = token.split(".")
    if json.loads(_unb64(header)).get("alg") != "HS256":
        return False
    return hmac.compare_digest(_sign(f"{header}.{payload}", key), signature)


def _renewed(token: str, key: bytes, expires: int) -> str:
    """Same header and access claim; only the expiry changes."""
    header = token.split(".")[0]
    claims = _claims(token) or {}
    claims["exp"] = expires
    payload = _b64(json.dumps(claims, separators=(",", ":")).encode("utf-8"))
    return f"{header}.{payload}.{_sign(f'{header}.{payload}', key)}"


def _probe(env: dict[str, str], token: str) -> tuple[int, int | None]:
    """Read-only collection lookup; returns (HTTP status or 0, points)."""
    url = env.get("QDRANT_URL", "http://127.0.0.1:6333").rstrip("/")
    collection = env.get("QDRANT_COLLECTION", "mediflow_knowledge")
    request = urllib.request.Request(f"{url}/collections/{collection}", headers={"api-key": token})
    try:
        with urllib.request.urlopen(request, timeout=5) as response:  # noqa: S310 - local URL
            return response.status, json.loads(response.read()).get("result", {}).get(
                "points_count"
            )
    except urllib.error.HTTPError as error:
        return error.code, None
    except OSError:
        return 0, None


def status() -> int:
    env = _read_env(APP_ENV)
    keys = [
        {"name": name, "hours_left": _hours_left(env[setting])}
        for name, setting in TOKENS.items()
        if env.get(setting)
    ]
    code, points = _probe(env, env.get(TOKENS["search"], ""))
    print(
        json.dumps(
            {
                "collection": env.get("QDRANT_COLLECTION", "mediflow_knowledge"),
                "keys": keys,
                "search_probe": code,
                "points": points,
            }
        )
    )
    return 0


def _rewrite(path: Path, replacements: dict[str, str]) -> None:
    text = path.read_bytes().decode("utf-8")
    lines, seen = [], set()
    for line in text.splitlines(keepends=True):
        name, sep, value = line.partition("=")
        if sep and name.strip() in replacements and not line.lstrip().startswith("#"):
            ending = line[len(line.rstrip("\r\n")) :]
            quote = value.strip()[:1] if value.strip()[:1] in {'"', "'"} else ""
            lines.append(f"{name}={quote}{replacements[name.strip()]}{quote}{ending}")
            seen.add(name.strip())
        else:
            lines.append(line)
    if seen != set(replacements):
        raise SystemExit(f"Not changed: {sorted(set(replacements) - seen)} missing from {path}")
    path.write_bytes("".join(lines).encode("utf-8"))


def renew(apply: bool) -> int:
    env = _read_env(APP_ENV)
    key = _read_env(SERVER_ENV).get(SERVER_KEY, "").encode("utf-8")
    if not key:
        print(f"Not changed: {SERVER_KEY} not found in {SERVER_ENV}")
        return 1
    current = {setting: env.get(setting, "") for setting in TOKENS.values()}
    for setting, token in current.items():
        if not token or _claims(token) is None:
            print(f"Not changed: {setting} is missing or is not a token")
            return 1
        if not _signed_by(token, key):
            print(f"Not changed: the server key did not sign the current {setting}")
            return 1
        print(f"{setting}: signed by the server key, {_hours_left(token)} h left")
    if not apply:
        print("Dry run only. Pass --apply to renew both tokens for seven days.")
        return 0

    expires = int(time.time()) + LIFETIME_SECONDS
    renewed = {setting: _renewed(token, key, expires) for setting, token in current.items()}
    for setting, token in renewed.items():
        code, points = _probe(env, token)
        if code != 200:
            print(f"Not changed: Qdrant answered HTTP {code} to the renewed {setting}")
            return 1
        print(f"{setting}: Qdrant accepts the renewed token ({points} chunks)")
    _rewrite(APP_ENV, renewed)
    if {s: _read_env(APP_ENV).get(s) for s in renewed} != renewed:
        print("backend/.env did not read back as written; check it by hand")
        return 1
    stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(expires))
    print(f"Renewed both tokens in backend/.env; they expire {stamp} (local time).")
    print("Restart the API if it is running.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    renew_parser = sub.add_parser("renew")
    renew_parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    return status() if args.command == "status" else renew(args.apply)


if __name__ == "__main__":
    sys.exit(main())
