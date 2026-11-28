"""Authorized evidence, indexed once per case, and its source-reference grammar.

:class:`FactEvidence` is everything a claim may be checked against. Every
value is analyzed with the bounded grammar of :mod:`app.llm.assertion_grammar`;
structured fields keep their field label instead of being flattened into text.
Import these names from :mod:`app.llm.fact_assertion`, the public entry point.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from app.llm.assertion_grammar import analyze_text, make_concept, normalize_text
from app.llm.assertion_lexicon import FIELD_LEVEL_NEGATIONS
from app.llm.assertion_model import Concept, EvidenceAssertion, Polarity
from app.llm.schemas import ClaimedFactField

__all__ = [
    "KEY_FIELD",
    "FactEvidence",
    "ParsedSourceRef",
    "document_source_ref",
    "encounter_reason_source_ref",
    "intake_source_ref",
    "parse_source_ref",
    "patient_source_ref",
]


#: Which structured record keys carry a clinical field label. Everything not
#: listed - demographic and encounter attributes - has no ``ClaimedFactField``
#: and is therefore matched field-agnostically.
KEY_FIELD: Mapping[str, ClaimedFactField] = {
    "allergies": ClaimedFactField.ALLERGIES,
    "medications": ClaimedFactField.MEDICATIONS,
    "labs": ClaimedFactField.LABS,
    "lab_results": ClaimedFactField.LABS,
    "vitals": ClaimedFactField.VITALS,
    "vital_signs": ClaimedFactField.VITALS,
    "procedures": ClaimedFactField.PROCEDURES,
    "history": ClaimedFactField.HISTORY,
    "past_medical_history": ClaimedFactField.HISTORY,
    "chief_complaint": ClaimedFactField.HISTORY,
}


#: Source-reference grammar shared by :meth:`FactEvidence.from_history` and the
#: Phase 11B evidence assembler. One definition, so the authorized-source
#: registry and the per-claim provenance mapping cannot drift apart.
#:
#:     intake:{intake_id}:{field}
#:     document:{document_id}
#:     encounter:{encounter_id}:reason
#:     patient:{key}
_HISTORY_REF_PREFIXES = ("intake:", "document:", "encounter:", "patient:")


@dataclass(frozen=True, slots=True)
class ParsedSourceRef:
    """A source reference decomposed into clinical identifiers."""

    kind: str
    source_id: str | None
    detail: str | None


def intake_source_ref(intake_id: object, field: str) -> str:
    return f"intake:{intake_id}:{field}"


def document_source_ref(document_id: object) -> str:
    return f"document:{document_id}"


def encounter_reason_source_ref(encounter_id: object) -> str:
    return f"encounter:{encounter_id}:reason"


def patient_source_ref(key: str) -> str:
    return f"patient:{key}"


def parse_source_ref(ref: str) -> ParsedSourceRef | None:
    """Decompose a reference produced by the helpers above.

    Returns ``None`` for anything that is not in the grammar - a
    model-supplied reference that does not parse is never treated as evidence.
    """

    if not ref.startswith(_HISTORY_REF_PREFIXES):
        return None
    if ref.startswith("intake:"):
        remainder = ref[len("intake:") :]
        source_id, sep, detail = remainder.partition(":")
        return ParsedSourceRef("intake", source_id or None, detail or None) if sep else None
    if ref.startswith("document:"):
        source_id = ref[len("document:") :]
        return ParsedSourceRef("document", source_id or None, None)
    if ref.startswith("encounter:"):
        remainder = ref[len("encounter:") :]
        source_id, sep, detail = remainder.partition(":")
        return ParsedSourceRef("encounter", source_id or None, detail or None) if sep else None
    if ref.startswith("patient:"):
        key = ref[len("patient:") :]
        return ParsedSourceRef("patient", None, key or None)
    return None


class _EvidenceCollector:
    """Accumulates the assertions and refused concepts of one evidence set."""

    __slots__ = ("assertions", "unparsed")

    def __init__(self) -> None:
        self.assertions: list[EvidenceAssertion] = []
        self.unparsed: set[Concept] = set()

    def add_text(self, text: str, field: ClaimedFactField | None, ref: str) -> None:
        """Analyze one value. A field-level denial (``none``) denies its field."""

        if normalize_text(text) in FIELD_LEVEL_NEGATIONS:
            if field is not None:
                self.assertions.append(
                    EvidenceAssertion(
                        concept=make_concept([]),
                        polarity=Polarity.NEGATED,
                        field=field,
                        value=None,
                        source_ref=ref,
                        source_kind="structured_field",
                    )
                )
            return
        analysis = analyze_text(text)
        self.unparsed.update(analysis.unparsed)
        for unit in analysis.units:
            self.assertions.append(
                EvidenceAssertion(
                    concept=unit.concept,
                    polarity=unit.polarity,
                    field=field,
                    value=unit.value,
                    source_ref=ref,
                    source_kind="structured_field" if field is not None else "free_text",
                    temporal_scope=unit.temporal_scope,
                )
            )


@dataclass(frozen=True, slots=True)
class FactEvidence:
    """Everything a claim may be checked against, indexed once per case."""

    assertions: tuple[EvidenceAssertion, ...]
    unparsed: frozenset[Concept]
    authorized_source_ids: frozenset[str]

    @classmethod
    def from_history(cls, history: Any) -> FactEvidence:
        """Build evidence from a Phase 11A ``PatientHistory``.

        Additive extension (Phase 11B): ``from_records``/``from_text`` and the
        verdict cascade are untouched. This walks the *bounded* history the
        retrieval layer already produced, so evidence can never be assembled
        from more than the caller was authorized to see.

        Every reference carries its provenance so ``classify_fact``'s
        ``UNAUTHORIZED_SOURCE`` step is meaningful: a claim citing something
        outside this registry is rejected before any content comparison.
        """

        collected = _EvidenceCollector()
        authorized: set[str] = set()

        demographics = getattr(history, "demographics", None)
        for key in ("first_name", "last_name", "date_of_birth", "sex"):
            value = getattr(demographics, key, None) if demographics is not None else None
            if value:
                ref = patient_source_ref(key)
                authorized.add(ref)
                authorized.add("patient")
                collected.add_text(str(value), None, ref)

        for item in getattr(history, "prior_encounters", ()) or ():
            encounter_id = getattr(item, "encounter_id", None)
            reason_ref = encounter_reason_source_ref(encounter_id)
            authorized.add(reason_ref)
            authorized.add(f"encounter:{encounter_id}")
            if getattr(item, "reason", None):
                collected.add_text(str(item.reason), None, reason_ref)

            intake_id = getattr(item, "intake_id", None)
            if intake_id is not None:
                authorized.add(f"intake:{intake_id}")
            for key, value in dict(getattr(item, "intake_fields", None) or {}).items():
                ref = intake_source_ref(intake_id, str(key))
                authorized.add(ref)
                collected.add_text(str(value), KEY_FIELD.get(str(key).casefold()), ref)

            for document in getattr(item, "documents", ()) or ():
                document_id = getattr(document, "document_id", None)
                ref = document_source_ref(document_id)
                authorized.add(ref)
                if getattr(document, "content", None):
                    collected.add_text(str(document.content), None, ref)

        return cls(
            assertions=tuple(collected.assertions),
            unparsed=frozenset(collected.unparsed),
            authorized_source_ids=frozenset(authorized),
        )

    @classmethod
    def from_records(
        cls,
        records: Mapping[str, Any] | None,
        knowledge: Mapping[str, Any] | None = None,
    ) -> FactEvidence:
        """Build evidence from structured records and knowledge passages.

        Structured fields are read **as a mapping** and never flattened into a
        string: the key becomes the assertion's field and the value is analyzed
        as text. Free text - passages, document bodies, encounter and
        appointment reasons - is analyzed with the same bounded grammar.
        """

        records = records or {}
        collected = _EvidenceCollector()

        intake = records.get("intake_context") or {}
        for key, value in dict(intake.get("structured_fields") or {}).items():
            collected.add_text(str(value), KEY_FIELD.get(str(key).casefold()), f"intake:{key}")

        patient = records.get("patient_context") or {}
        for key in ("first_name", "last_name", "date_of_birth", "sex"):
            if patient.get(key):
                collected.add_text(str(patient[key]), None, f"patient:{key}")
        encounter = records.get("encounter_context") or {}
        if encounter.get("reason"):
            collected.add_text(str(encounter["reason"]), None, "encounter:reason")
        for item in records.get("appointments") or []:
            if isinstance(item, dict) and item.get("reason"):
                collected.add_text(str(item["reason"]), None, "appointment:reason")

        knowledge = knowledge or {}
        for item in knowledge.get("passages") or []:
            if isinstance(item, dict) and item.get("text"):
                collected.add_text(str(item["text"]), None, f"chunk:{item.get('chunk_id')}")
        for item in records.get("clinical_documents") or []:
            if isinstance(item, dict) and item.get("content"):
                collected.add_text(str(item["content"]), None, "document:content")

        return cls(
            assertions=tuple(collected.assertions),
            unparsed=frozenset(collected.unparsed),
            authorized_source_ids=_record_source_ids(records),
        )

    @classmethod
    def from_text(
        cls, corpus: str, *, authorized_source_ids: set[str] | None = None
    ) -> FactEvidence:
        """Seam for genuinely unstructured text and for unit tests.

        Never used to rebuild structure from flattened structured records: the
        field label of a structured field is only known from the mapping, so
        flattening destroys it.
        """

        analysis = analyze_text(corpus)
        return cls(
            assertions=tuple(
                EvidenceAssertion(
                    concept=unit.concept,
                    polarity=unit.polarity,
                    field=None,
                    value=unit.value,
                    source_ref="text",
                    source_kind="free_text",
                    temporal_scope=unit.temporal_scope,
                )
                for unit in analysis.units
            ),
            unparsed=analysis.unparsed,
            authorized_source_ids=frozenset(authorized_source_ids or ()),
        )


def _record_source_ids(records: Mapping[str, Any]) -> frozenset[str]:
    """The authorized source registry: each ``source_id`` and ``type:id`` pair."""

    sources: set[str] = set()
    for item in records.get("source_metadata") or []:
        if not isinstance(item, dict):
            continue
        source_id = str(item.get("source_id") or "")
        source_type = str(item.get("source_type") or "")
        if source_id:
            sources.add(source_id)
            if source_type:
                sources.add(f"{source_type}:{source_id}")
    return frozenset(sources)
