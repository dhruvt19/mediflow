"""Validate PR descriptions without executing untrusted event text."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

REQUIRED = (
    "Problem",
    "Scope and affected components",
    "Implementation rationale",
    "Test evidence",
    "Security considerations",
    "Compatibility",
    "Migration and data preservation",
    "Rollback or recovery",
    "Documentation",
    "AI evaluation evidence",
    "Owner review",
)


def validate(body: str) -> list[str]:
    """Require real content in each review section, not checked empty boxes."""
    sections = {
        name.strip().lower(): content.strip()
        for name, content in re.findall(
            r"^## ([^\n]+)\n(.*?)(?=^## |\Z)", body, flags=re.MULTILINE | re.DOTALL
        )
    }
    missing = []
    for name in REQUIRED:
        content = re.sub(r"<!--.*?-->", "", sections.get(name.lower(), ""), flags=re.DOTALL).strip()
        if not content or content in {"-", "[ ]", "- [ ]"}:
            missing.append(name)
    return missing


def main() -> int:
    """Non-PR invocations are explicitly not applicable, not fabricated reviews."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--event", type=Path, required=True)
    args = parser.parse_args()
    event = json.loads(args.event.read_text(encoding="utf-8"))
    if "pull_request" not in event:
        print(json.dumps({"status": "NOT_APPLICABLE", "reason": "No PR description in this event"}))
        return 0
    missing = validate(event["pull_request"].get("body") or "")
    print(json.dumps({"status": "FAIL" if missing else "PASS", "missing_sections": missing}))
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
