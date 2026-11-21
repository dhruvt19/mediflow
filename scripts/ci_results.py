"""Require a successful result from every mandatory PR gate."""

from __future__ import annotations

import json
import os

REQUIRED = frozenset(
    {"policy", "frontend", "backend-checks", "negative-gates", "acceptance", "image-security"}
)


def validate(results: dict) -> dict:
    """Missing, failed, cancelled, skipped and unknown outcomes all block the PR."""
    if set(results) != REQUIRED:
        raise ValueError("The complete mandatory job set is required")
    failures = {
        name: result.get("result")
        for name, result in results.items()
        if result.get("result") != "success"
    }
    return {"status": "FAIL" if failures else "PASS", "failures": failures}


def main() -> int:
    """Read GitHub's structured needs context, never interpolate it into shell code."""
    try:
        result = validate(json.loads(os.environ["REQUIRED_RESULTS"]))
    except (KeyError, ValueError, TypeError, AttributeError):
        result = {"status": "FAIL", "reason": "Mandatory job result evidence is invalid"}
    print(json.dumps(result))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
