"""Validate PR descriptions without executing untrusted event text."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from markdown_it import MarkdownIt
from markdown_it.token import Token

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


def _inline_text(token: Token) -> str:
    """Count visible text/code/alt text; HTML comments cannot supply review content."""
    return "".join(
        child.content
        for child in token.children or []
        if child.type in {"text", "code_inline", "image"}
    )


def _sections(body: str) -> dict[str, list[list[str]]]:
    """Use CommonMark tokens so comments/fenced examples cannot fabricate sections."""
    result: dict[str, list[list[str]]] = {}
    current: list[str] | None = None
    heading_title_index = -1
    tokens = MarkdownIt("commonmark").parse(body)
    for index, token in enumerate(tokens):
        if token.type == "heading_open" and token.tag == "h2" and token.level == 0:
            current = []
            name = _inline_text(tokens[index + 1]).strip().lower()
            result.setdefault(name, []).append(current)
            heading_title_index = index + 1
        elif current is not None and token.type == "inline" and index != heading_title_index:
            current.append(_inline_text(token))
        elif current is not None and token.type in {"fence", "code_block"}:
            current.append(token.content)
    return result


def validate(body: str) -> list[str]:
    """Require one visible, nonempty occurrence of every mandatory review section."""
    sections = _sections(body)
    missing = []
    for name in REQUIRED:
        occurrences = sections.get(name.lower(), [])
        if len(occurrences) != 1:
            missing.append(name)
            continue
        content = "\n".join(occurrences[0]).strip()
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
