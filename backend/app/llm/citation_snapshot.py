"""Provenance snapshots of the knowledge passages a draft cites (AUD-021).

A citation names a logical ``chunk_id``, and a later re-ingestion may replace
that chunk's text. Each stored revision therefore pins every citation to the
exact text it relied on: document, version, section, the SHA-256 of the text
and the index generation it was read from. The corpus is version-controlled,
so the pinned text is always recoverable, and a changed source is detectable
by comparing the stored hash with the live one.

The passage *text* itself is deliberately not copied into the draft or the
revision: stored drafts must never contain source text that grounding did not
accept as a claim (the adversarial grounding suite enforces this).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass
from typing import Any

from app.rag.ids import content_sha256


@dataclass(frozen=True, slots=True)
class CitedPassage:  # pylint: disable=too-many-instance-attributes
    """Which exact passage a citation pointed at, when it was cited.

    One immutable provenance record; every field is part of the snapshot.
    """

    chunk_id: str
    document_id: str
    title: str
    section: str
    version: str
    source_reference: str
    content_sha256: str
    index_generation: str

    @classmethod
    def from_passage(cls, passage: Mapping[str, Any]) -> CitedPassage:
        text = str(passage.get("text") or "")
        return cls(
            chunk_id=str(passage.get("chunk_id") or ""),
            document_id=str(passage.get("document_id") or ""),
            title=str(passage.get("title") or ""),
            section=str(passage.get("section") or ""),
            version=str(passage.get("version") or ""),
            source_reference=str(passage.get("source_reference") or ""),
            # Chunks indexed before AUD-021 carry no stored hash; the retrieved
            # text is what was cited, so its hash is computed here instead.
            content_sha256=str(passage.get("content_sha256") or "") or content_sha256(text),
            index_generation=str(passage.get("index_generation") or ""),
        )

    def as_dict(self) -> dict[str, str]:
        return asdict(self)


def snapshot_cited_passages(
    cited_ids: Iterable[str], knowledge: Mapping[str, Any] | None
) -> list[dict[str, str]]:
    """The retrieved passages named by ``cited_ids``, in first-cited order.

    Ids that were not retrieved are skipped: grounding has already rejected
    them, and a snapshot must never invent a source.
    """

    if not knowledge:
        return []
    retrieved = {
        str(passage["chunk_id"]): passage
        for passage in knowledge.get("passages") or []
        if isinstance(passage, Mapping) and passage.get("chunk_id")
    }
    ordered = dict.fromkeys(str(item) for item in cited_ids)
    return [
        CitedPassage.from_passage(retrieved[chunk_id]).as_dict()
        for chunk_id in ordered
        if chunk_id in retrieved
    ]
