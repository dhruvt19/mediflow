"""Deterministic prose support from already-authorized patient record content.

This is not an authorization layer. Retrieval must authorize first. Model
references select evidence within that snapshot; they cannot add evidence.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import replace
from typing import Any

from app.llm.assertion_lexicon import FIELD_LEVEL_NEGATIONS
from app.llm.fact_assertion import (
    KEY_FIELD,
    Concept,
    EvidenceAssertion,
    FactClassification,
    FactEvidence,
    FactVerdict,
    Polarity,
    VerdictReason,
    classify_text,
)
from app.orchestration.state import RecordsRetrievalResult


def patient_record_evidence(records: RecordsRetrievalResult | None) -> FactEvidence:
    """Retain explicit field denials inside compound structured entries.

    The shared parser handles whole-field denials. Splitting a compound entry
    can otherwise discard an empty-concept denial such as 'no known allergies'
    while retaining the positive entry. These additional denials only withhold
    support; they never establish a new patient fact or resolve a conflict.
    """
    snapshot = records or {}
    evidence = FactEvidence.from_records(snapshot)
    intake = snapshot.get("intake_context") or {}
    denials = []
    for key, value in (intake.get("structured_fields") or {}).items():
        field = KEY_FIELD.get(str(key).casefold())
        if field is None or not isinstance(value, str):
            continue
        if not any(
            item.field is field and item.polarity is Polarity.POSITIVE
            for item in evidence.assertions
        ):
            continue
        fragments = re.split(r"[;\n]|(?<!\d)\.(?!\d)", value)
        if len(fragments) < 2:
            continue
        for fragment in fragments:
            normalized = " ".join(unicodedata.normalize("NFKC", fragment).casefold().split())
            if normalized and normalized in FIELD_LEVEL_NEGATIONS:
                denials.append(
                    EvidenceAssertion(
                        concept=Concept(tokens=(), canonical=()),
                        polarity=Polarity.NEGATED,
                        field=field,
                        value=None,
                        source_ref=f"intake:{key}",
                        source_kind="structured_field",
                    )
                )
    return replace(evidence, assertions=(*evidence.assertions, *denials))


def record_conflicts(records: RecordsRetrievalResult | None) -> list[str]:
    """Structured fields whose authorized entries assert and deny the same thing.

    Derived from the record alone, never from model output, so a draft can
    disclose the conflict even when the model ignored it.
    """
    evidence = patient_record_evidence(records)
    conflicted: set[str] = set()
    for denial in evidence.assertions:
        if denial.field is None or denial.polarity is not Polarity.NEGATED:
            continue
        if any(
            item.field is denial.field
            and item.polarity is Polarity.POSITIVE
            and (
                denial.concept.is_field_level or item.concept.canonical == denial.concept.canonical
            )
            for item in evidence.assertions
        ):
            conflicted.add(denial.field.value)
    return sorted(conflicted)


class PatientRecordGroundingValidator:
    """Reuse the assertion cascade without trusting model field/provenance labels."""

    def __init__(self, records: RecordsRetrievalResult | None) -> None:
        snapshot = records or {}
        self._all = _prose_evidence(patient_record_evidence(snapshot))
        self._sources: dict[str, FactEvidence] = {}
        self._ambiguous: set[str] = set()
        for metadata in snapshot.get("source_metadata") or []:
            kind = str(metadata.get("source_type") or "")
            identifier = str(metadata.get("source_id") or "")
            selected = _select_record(snapshot, kind, identifier)
            if not identifier or selected is None:
                continue
            evidence = patient_record_evidence(selected)
            self._sources[f"{kind}:{identifier}"] = evidence
            if identifier in self._sources:
                self._ambiguous.add(identifier)
            self._sources[identifier] = evidence

    def supports(self, text: str, source_ids: list[str]) -> bool:
        """Every assertion must be established; any unresolved reference fails closed."""
        return self.classify(text, source_ids).is_supported

    def classify(self, text: str, source_ids: list[str]) -> FactClassification:
        """The verdict behind :meth:`supports`, kept for the grounding audit trail."""
        overall = classify_text(text, self._all)
        if not source_ids or not overall.is_supported:
            # A model-selected supporting source cannot hide conflicting
            # evidence elsewhere in the already-authorized record snapshot.
            return overall
        if any(ref not in self._sources or ref in self._ambiguous for ref in source_ids):
            return FactClassification(FactVerdict.UNSUPPORTED, VerdictReason.UNAUTHORIZED_SOURCE)
        selected = [self._sources[ref] for ref in dict.fromkeys(source_ids)]
        evidence = _prose_evidence(
            FactEvidence(
                assertions=tuple(item for source in selected for item in source.assertions),
                unparsed=frozenset(item for source in selected for item in source.unparsed),
                authorized_source_ids=frozenset(),
            )
        )
        return classify_text(text, evidence)


def _prose_evidence(evidence: FactEvidence) -> FactEvidence:
    # Prose has no trusted structured field label. Concrete concept/value and
    # polarity comparisons remain authoritative across structured fields.
    # Keep field-level denials scoped: an empty concept cannot deny every field.
    assertions = [
        replace(item, field=None) if not item.concept.is_field_level else item
        for item in evidence.assertions
    ]
    # Preserve the cascade's field-level contradiction rule when a structured
    # field explicitly denies concepts also present in that same field. This
    # only withholds support; it never adds positive evidence or infers a field
    # from model prose (e.g. an allergy denial must not deny measured WBC).
    for denial in evidence.assertions:
        if not denial.concept.is_field_level or denial.polarity is not Polarity.NEGATED:
            continue
        assertions.extend(
            replace(denial, concept=item.concept, field=None)
            for item in evidence.assertions
            if not item.concept.is_field_level and item.field is denial.field
        )
    return replace(
        evidence,
        assertions=tuple(assertions),
    )


def _select_record(
    records: RecordsRetrievalResult | dict[str, Any], kind: str, identifier: str
) -> dict[str, Any] | None:
    """Bind an allow-listed reference to its actual record, never its label alone."""
    context_keys = {
        "patient": "patient_context",
        "encounter": "encounter_context",
        "intake_record": "intake_context",
    }
    if kind in context_keys:
        key = context_keys[kind]
        context = records.get(key) or {}
        if str(context.get("id") or "") == identifier:
            return {key: context}
    collection_keys = {"clinical_document": "clinical_documents", "appointment": "appointments"}
    if kind in collection_keys:
        key = collection_keys[kind]
        for record in records.get(key) or []:
            if str(record.get("id") or "") == identifier:
                return {key: [record]}
    return None
