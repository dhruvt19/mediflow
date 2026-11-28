"""Deterministic semantic-aware markdown chunking.

Pipeline:

    Document
      -> ATX heading sections
      -> paragraphs / numbered procedure groups
      -> packed chunks with heading prefixes
      -> controlled trailing overlap

Character budgets approximate tokens at ~4 characters/token:

    target  ~450 tokens  (1800 chars)
    min     ~100 tokens  (400 chars)
    max     ~800 tokens  (3200 chars)
    overlap ~75 tokens   (300 chars)
"""

from __future__ import annotations

import re

from app.rag.ids import content_sha256, make_chunk_id
from app.rag.models import DocumentChunk, SourceDocument

TARGET_CHARS = 1800
MIN_CHARS = 400
MAX_CHARS = 3200
OVERLAP_CHARS = 300
#: Joins the labels of every section a merged chunk spans.
SECTION_SEPARATOR = "; "

_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_NUMBERED = re.compile(r"^\s*\d+[.)]\s+")


def chunk_document(document: SourceDocument) -> list[DocumentChunk]:
    sections = _split_sections(document.text)
    units: list[tuple[str, str]] = []
    for heading, body in sections:
        for block in _blocks_from_section(body):
            units.append((heading, block))
    packed = _pack_units(document.title, units)
    return [
        DocumentChunk(
            chunk_id=make_chunk_id(document.document_id, document.version, index),
            document_id=document.document_id,
            chunk_index=index,
            text=text,
            title=document.title,
            section=section,
            document_type=document.document_type,
            category=document.category,
            department=document.department,
            version=document.version,
            effective_date=document.effective_date,
            source=document.source,
            tags=document.tags,
            source_reference=f"{document.document_id}@{document.version}#{index}",
            content_sha256=content_sha256(text),
        )
        for index, (section, text) in enumerate(packed)
    ]


def _split_sections(text: str) -> list[tuple[str, str]]:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    sections: list[tuple[str, list[str]]] = []
    current_heading = "Introduction"
    current_lines: list[str] = []
    for line in lines:
        match = _HEADING.match(line)
        if match:
            if any(part.strip() for part in current_lines):
                sections.append((current_heading, current_lines))
            current_heading = match.group(2).strip()
            current_lines = []
            continue
        current_lines.append(line)
    if any(part.strip() for part in current_lines):
        sections.append((current_heading, current_lines))
    return [(heading, "\n".join(body_lines).strip()) for heading, body_lines in sections]


def _blocks_from_section(body: str) -> list[str]:
    if not body.strip():
        return []
    paragraphs = re.split(r"\n\s*\n", body.strip())
    grouped: list[str] = []
    numbered_run: list[str] = []
    for paragraph in paragraphs:
        cleaned = paragraph.strip()
        if not cleaned:
            continue
        if _NUMBERED.match(cleaned.split("\n", 1)[0]):
            numbered_run.append(cleaned)
            continue
        if numbered_run:
            grouped.append("\n".join(numbered_run))
            numbered_run = []
        grouped.append(cleaned)
    if numbered_run:
        grouped.append("\n".join(numbered_run))
    return grouped


def _pack_units(title: str, units: list[tuple[str, str]]) -> list[tuple[str, str]]:
    if not units:
        return []

    packed: list[tuple[str, str]] = []
    section = units[0][0]
    parts: list[str] = []

    def emit() -> None:
        nonlocal parts
        if not parts:
            return
        text = _render_chunk(title, section, parts)
        if len(text) > MAX_CHARS:
            packed.extend(_split_oversized(title, section, parts))
        else:
            packed.append((section, text))
        parts = []

    for next_section, block in units:
        if parts and next_section != section:
            emit()
            section = next_section
        trial_parts = [*parts, block]
        trial = _render_chunk(title, next_section, trial_parts)
        if parts and len(trial) > TARGET_CHARS:
            emit()
            overlap = _trailing_overlap(packed[-1][1]) if packed else ""
            parts = [piece for piece in (overlap, block) if piece]
            section = next_section
            if len(_render_chunk(title, section, parts)) > MAX_CHARS:
                emit()
            continue
        parts = trial_parts
        section = next_section
        if len(trial) >= TARGET_CHARS:
            emit()
            overlap = _trailing_overlap(packed[-1][1]) if packed else ""
            parts = [overlap] if overlap else []

    emit()
    return _merge_tiny(packed)


def _render_chunk(title: str, section: str, parts: list[str]) -> str:
    body = "\n\n".join(part.strip() for part in parts if part and part.strip())
    return f"# {title}\n\n## {section}\n\n{body}".strip()


def _trailing_overlap(chunk_text: str) -> str:
    pieces = chunk_text.split("\n\n")
    body = pieces[-1] if len(pieces) >= 3 else chunk_text
    body = body.strip()
    if len(body) <= OVERLAP_CHARS:
        return body
    return body[-OVERLAP_CHARS:].strip()


def _split_oversized(title: str, section: str, parts: list[str]) -> list[tuple[str, str]]:
    result: list[tuple[str, str]] = []
    current: list[str] = []
    for part in parts:
        fragments = [part] if len(part) <= MAX_CHARS else _hard_split(part, MAX_CHARS - 240)
        for fragment in fragments:
            trial = _render_chunk(title, section, [*current, fragment])
            if current and len(trial) > MAX_CHARS:
                result.append((section, _render_chunk(title, section, current)))
                current = [fragment]
            else:
                current.append(fragment)
    if current:
        result.append((section, _render_chunk(title, section, current)))
    return result


def _hard_split(text: str, size: int) -> list[str]:
    pieces: list[str] = []
    remaining = text.strip()
    while remaining:
        pieces.append(remaining[:size].strip())
        remaining = remaining[size:].strip()
    return pieces


def _merge_tiny(packed: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Fold chunks under ``MIN_CHARS`` into their predecessor.

    The merged chunk keeps every section it spans, in order and without
    repeats (AUD-051, AI-20): ``"Purpose; Scope; Procedure"``. Its text, and so
    its id and content hash, is unchanged by the labelling.
    """

    if len(packed) <= 1:
        return packed
    cleaned: list[tuple[list[str], str]] = []
    for section, text in packed:
        if cleaned and len(text) < MIN_CHARS:
            prev_sections, prev_text = cleaned[-1]
            merged = f"{prev_text}\n\n{text}"
            if len(merged) <= MAX_CHARS:
                if section not in prev_sections:
                    prev_sections.append(section)
                cleaned[-1] = (prev_sections, merged)
                continue
        cleaned.append(([section], text))
    return [(SECTION_SEPARATOR.join(sections), text) for sections, text in cleaned]
