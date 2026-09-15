"""Parse a controlled markdown corpus from the local filesystem.

Security: the parser only reads files under an allowed corpus root.
It never fetches URLs, never follows ``..`` out of the root, and never
executes file contents.
"""

from __future__ import annotations

import re
from pathlib import Path

from app.core.exceptions import KnowledgeIngestionError
from app.rag.models import SourceDocument

_FRONTMATTER = re.compile(r"\A---\s*\n(.*?)\n---\s*\n(.*)\Z", re.DOTALL)
_REQUIRED_FIELDS = (
    "document_id",
    "title",
    "source",
    "document_type",
    "version",
    "effective_date",
    "category",
    "department",
)
_ALLOWED_SUFFIXES = {".md", ".txt"}


def default_corpus_root() -> Path:
    """Version-controlled synthetic corpus shipped with the backend."""

    return Path(__file__).resolve().parents[2] / "data" / "knowledge" / "corpus"


def load_corpus(corpus_root: Path | None = None) -> list[SourceDocument]:
    root = (corpus_root or default_corpus_root()).resolve()
    if not root.is_dir():
        raise KnowledgeIngestionError(f"Corpus directory does not exist: {root.name}")
    documents: list[SourceDocument] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in _ALLOWED_SUFFIXES:
            continue
        _assert_inside_root(root, path)
        documents.append(parse_source_file(path, corpus_root=root))
    if not documents:
        raise KnowledgeIngestionError("The corpus directory contains no markdown/text documents.")
    ids = [document.document_id for document in documents]
    if len(ids) != len(set(ids)):
        raise KnowledgeIngestionError("Corpus contains duplicate document_id values.")
    return documents


def parse_source_file(path: Path, *, corpus_root: Path) -> SourceDocument:
    _assert_inside_root(corpus_root, path)
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise KnowledgeIngestionError(f"Unable to read corpus file {path.name}.") from exc
    return parse_source_text(raw, relative_path=_relative_posix(corpus_root, path))


def parse_source_text(raw: str, *, relative_path: str) -> SourceDocument:
    match = _FRONTMATTER.match(raw.strip())
    if not match:
        raise KnowledgeIngestionError(
            f"{relative_path} is missing YAML frontmatter delimited by --- lines."
        )
    meta = _parse_frontmatter(match.group(1), relative_path=relative_path)
    body = match.group(2).strip()
    if not body:
        raise KnowledgeIngestionError(f"{relative_path} has empty document body.")
    tags = _parse_tags(meta.get("tags", ""), relative_path=relative_path)
    return SourceDocument(
        document_id=_require(meta, "document_id", relative_path),
        title=_require(meta, "title", relative_path),
        source=_require(meta, "source", relative_path),
        document_type=_require(meta, "document_type", relative_path),
        version=_require(meta, "version", relative_path),
        effective_date=_require(meta, "effective_date", relative_path),
        category=_require(meta, "category", relative_path),
        department=_require(meta, "department", relative_path),
        tags=tags,
        text=body,
        relative_path=relative_path,
    )


def _assert_inside_root(root: Path, path: Path) -> None:
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError as exc:
        raise KnowledgeIngestionError("Corpus path escapes the allowed corpus root.") from exc


def _relative_posix(root: Path, path: Path) -> str:
    return path.resolve().relative_to(root.resolve()).as_posix()


def _parse_frontmatter(block: str, *, relative_path: str) -> dict[str, str]:
    parsed: dict[str, str] = {}
    for raw_line in block.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if ":" not in line:
            raise KnowledgeIngestionError(
                f"{relative_path} has a malformed frontmatter line: {line!r}."
            )
        key, value = line.split(":", 1)
        parsed[key.strip()] = value.strip().strip('"').strip("'")
    missing = [field for field in _REQUIRED_FIELDS if field not in parsed or not parsed[field]]
    if missing:
        raise KnowledgeIngestionError(
            f"{relative_path} is missing required frontmatter: {', '.join(missing)}."
        )
    return parsed


def _require(meta: dict[str, str], field: str, relative_path: str) -> str:
    value = meta.get(field, "").strip()
    if not value:
        raise KnowledgeIngestionError(f"{relative_path} is missing {field}.")
    if field == "document_id" and ("/" in value or "\\" in value or ".." in value):
        raise KnowledgeIngestionError(f"{relative_path} has an invalid document_id.")
    return value


def _parse_tags(raw: str, *, relative_path: str) -> tuple[str, ...]:
    if not raw:
        return ()
    body = raw.strip()
    if body.startswith("[") and body.endswith("]"):
        body = body[1:-1]
    tags = [item.strip().strip('"').strip("'") for item in body.split(",") if item.strip()]
    if any(".." in tag or "/" in tag for tag in tags):
        raise KnowledgeIngestionError(f"{relative_path} has an invalid tag.")
    return tuple(tags)
