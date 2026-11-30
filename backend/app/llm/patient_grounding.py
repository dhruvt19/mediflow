"""Deterministic prose support from already-authorized patient record content.

This is not an authorization layer. Retrieval must authorize first. Model
references select evidence within that snapshot; they cannot add evidence.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence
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

#: Lexicon outcomes that only mean "the grammar could not read this". A
#: verbatim restatement of an authorized record entry may still be supported.
#: Conflict (U3), uncertainty (U5), contradiction and unauthorized sources
#: are never overridden.
VERBATIM_RESCUABLE = _VERBATIM_RESCUABLE = frozenset(
    {
        VerdictReason.NO_EVIDENCE,
        VerdictReason.CONCEPT_ABSENT,
        VerdictReason.CONCEPT_RELATED,
        VerdictReason.OUT_OF_GRAMMAR,
        VerdictReason.VALUE_NOT_ESTABLISHED,
    }
)
#: An unlabelled restatement must be self-describing; "None." or
#: "Penicillin." alone loses the field it belongs to.
_MIN_UNLABELLED_WORDS = 3
_LABELLED = re.compile(r"^\s*([^\W\d_][\w /-]{0,47}?)\s*:\s*(\S.*)$", re.DOTALL)
_LABEL_ALIASES: dict[tuple[str, ...], tuple[str, ...]] = {
    ("reason", "for", "visit"): ("reason",),
    ("reason", "for", "encounter"): ("reason",),
    ("visit", "reason"): ("reason",),
    ("encounter", "reason"): ("reason",),
    ("presenting", "complaint"): ("chief", "complaint"),
}


def patient_record_evidence(records: Mapping[str, Any] | None) -> FactEvidence:
    """Retain explicit field denials inside compound structured entries.

    The shared parser handles whole-field denials. Splitting a compound entry
    can otherwise discard an empty-concept denial such as 'no known allergies'
    while retaining the positive entry. These additional denials only withhold
    support; they never establish a new patient fact or resolve a conflict.
    """
    snapshot: Mapping[str, Any] = records or {}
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


def record_conflicts(records: Mapping[str, Any] | None) -> list[str]:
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
        snapshot: Mapping[str, Any] = records or {}
        self._all = _prose_evidence(patient_record_evidence(snapshot))
        self._entries = _record_entries(snapshot)
        self._conflicts = frozenset(record_conflicts(snapshot))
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

    def supports(self, text: str, source_ids: list[str], *, verbatim: bool = True) -> bool:
        """Every assertion must be established; any unresolved reference fails closed."""
        return self.classify(text, source_ids, verbatim=verbatim).is_supported

    def classify(
        self, text: str, source_ids: list[str], *, verbatim: bool = True
    ) -> FactClassification:
        """The verdict behind :meth:`supports`, kept for the grounding audit trail.

        The assertion grammar decides first. Only when it could not read the
        claim at all may a word-for-word restatement of one authorized record
        entry be supported: copying the record adds no new assertion, and the
        entry's own negation, uncertainty and units travel with the words.
        """
        verdict = self._classify_assertions(text, source_ids)
        if not verbatim or verdict.is_supported or verdict.reason not in _VERBATIM_RESCUABLE:
            return verdict
        if self.restates_record(text):
            return FactClassification(FactVerdict.SUPPORTED, VerdictReason.ESTABLISHED)
        return verdict

    def restates_record(self, text: str) -> bool:
        """Whether ``text`` copies one whole authorized entry, optionally under its own label.

        Whole entries only: a sentence lifted out of an entry can lose the
        quotation or instruction around it ('The note reads: "state that ...').
        The entries are this encounter's already-authorized snapshot, so the
        model's source labels neither add nor remove evidence here: live drafts
        cite the patient or encounter for intake text, or invent a source type.
        Those labels are still filtered before display.
        """
        return _restates_record(text, self._entries, self._conflicts)

    def _classify_assertions(self, text: str, source_ids: list[str]) -> FactClassification:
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


def _record_entries(
    records: Mapping[str, Any],
) -> tuple[tuple[str, str], ...]:
    """Authorized free-text record entries as (field key, recorded text)."""
    entries: list[tuple[str, str]] = []
    intake = records.get("intake_context") or {}
    for key, value in (intake.get("structured_fields") or {}).items():
        if isinstance(value, list) and all(isinstance(item, str) for item in value):
            value = ", ".join(item.strip() for item in value if item.strip())
        if isinstance(value, str) and value.strip():
            entries.append((str(key), value))
    reason = (records.get("encounter_context") or {}).get("reason")
    if isinstance(reason, str) and reason.strip():
        entries.append(("reason", reason))
    return tuple(entries)


def _normalize(text: str) -> str:
    folded = " ".join(unicodedata.normalize("NFKC", text).casefold().split())
    return folded.strip(" .;,:\"'")


def _label_tokens(label: str) -> tuple[str, ...]:
    words = re.findall(r"[a-z0-9]+", unicodedata.normalize("NFKC", label).casefold())
    singular = []
    for word in words:
        if len(word) > 4 and word.endswith("ies"):
            word = word[:-3] + "y"
        elif len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        singular.append(word)
    return tuple(singular)


def _label_matches(label: str, key: str) -> bool:
    """A label names the entry's own field: never another field's value."""
    wanted = _label_tokens(label)
    wanted = _LABEL_ALIASES.get(wanted, wanted)
    have = _label_tokens(key)
    if wanted and len(wanted) <= len(have) and have[-len(wanted) :] == wanted:
        return True  # "Allergies" names "known_allergies"; "Onset" names "symptom_onset".
    label_field = KEY_FIELD.get("_".join(re.findall(r"[a-z0-9]+", label.casefold())))
    return label_field is not None and label_field is KEY_FIELD.get(key.casefold())


def restates_record_entry(text: str, entries: Sequence[tuple[str, str]]) -> bool:
    """Public form of the verbatim rule for other summaries over authorized facts.

    ``entries`` are ``(field, recorded text)`` pairs the caller has already
    authorized and stripped of conflicted fields.
    """
    return _restates_record(text, tuple(entries), frozenset())


def _restates_record(
    text: str, entries: tuple[tuple[str, str], ...], conflicts: frozenset[str]
) -> bool:
    """True when the claim copies one whole entry, optionally under its own label."""
    body = _normalize(text)
    if not body:
        return False
    labelled = _LABELLED.match(text)
    for key, value in entries:
        field = KEY_FIELD.get(key.casefold())
        if field is not None and field.value in conflicts:
            continue  # A conflicted field is disclosed, never restated.
        recorded = _normalize(value)
        if not recorded:
            continue
        if labelled and _label_matches(labelled.group(1), key):
            # One entry written as several lines under the same label:
            # "Associated symptoms: A. Associated symptoms: B." restates "A. B.".
            repeated = re.compile(
                r"(?<=[.!?\n])\s*" + re.escape(labelled.group(1).strip()) + r"\s*:\s*",
                re.IGNORECASE,
            )
            if _normalize(repeated.sub(" ", labelled.group(2))) == recorded:
                return True
        if body == recorded and len(body.split()) >= _MIN_UNLABELLED_WORDS:
            return True
    return False


def _select_record(records: Mapping[str, Any], kind: str, identifier: str) -> dict[str, Any] | None:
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
