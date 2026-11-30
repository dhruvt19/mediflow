"""Pure, deterministic analysis over historical facts and intake state.

Phase 11B-2 and 11B-3. Everything here is:

* **deterministic** - the same inputs always produce the same outputs;
* **side-effect free** - no database, no LLM, no mutation, no persistence;
* **order-independent** - nothing is inferred from the order a query returned
  rows in, because retrieval order is not clinical chronology.

These are domain rules. No model decides them.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime

from app.llm.fact_assertion import (
    FactClassification,
    FactEvidence,
    FactVerdict,
    VerdictReason,
    analyze_claim,
    classify_fact,
    classify_text,
)
from app.llm.patient_grounding import VERBATIM_RESCUABLE, restates_record_entry
from app.llm.schemas import ClaimedFactField
from app.llm.sentences import split_claims
from app.schemas.patient_intake import (
    HistoricalFact,
    HistoricalFactStatus,
)
from app.schemas.pre_visit_summary import (
    ClaimSource,
    InformationGap,
    InformationGapOrigin,
    InformationGapStatus,
    SummaryClaim,
    SummaryConflict,
)

#: Semantic groups: intake keys that describe the same clinical concept.
#: Shared by history fact extraction and conflict detection so "medications"
#: and "current_medications" can never be treated as different fields in one
#: place and the same field in another.
SEMANTIC_GROUPS: Mapping[str, frozenset[str]] = {
    "medications": frozenset({"medications", "current_medications", "medication"}),
    "allergies": frozenset({"allergies", "allergy"}),
    "investigations": frozenset({"labs", "lab_results", "investigations", "imaging"}),
    "documented_diagnoses": frozenset({"diagnoses", "diagnosis", "documented_diagnoses"}),
}

_DEFAULT_GROUP = "other"

#: Other names a recorded group may be stated under. The claim schema has no
#: diagnosis category, so a model files a documented diagnosis as "history"
#: (both Claude Opus 5.5 and Sonnet 5 did on 28 Nov). Such a claim or narrative
#: line still has to copy the recorded value exactly and is never accepted for a
#: conflicted group - this is narrower than the "other" category, which may name
#: any group.
ALSO_STATED_AS: Mapping[str, frozenset[str]] = {
    "documented_diagnoses": frozenset({"history"}),
}


def semantic_group(field: str) -> str:
    """The clinical concept a field name belongs to."""

    folded = field.strip().casefold()
    for group, keys in SEMANTIC_GROUPS.items():
        if folded in keys:
            return group
    return folded or _DEFAULT_GROUP


def _value_key(value: object) -> str:
    """Canonical form of a fact value, for "is this the same value?".

    Whitespace- and case-insensitive so ``metformin 500 mg`` and
    ``metformin 500mg`` compare equal while ``X`` and ``Y`` do not. Closing
    punctuation does not change what was recorded either: the patient's
    "No known allergies." is the claim "No known allergies". Deliberately
    conservative otherwise: when in doubt two values are treated as
    *different*, which can only surface a conflict, never hide one.

    This is the single comparison key for both conflict detection and claim
    matching. (A second, slightly different ``_value_key`` defined further down
    this module on 27 Nov silently replaced this one at import time and made
    ``500 mg`` and ``500mg`` a conflict; the two are now one function.)
    """

    return "".join(str(value).split()).rstrip(".;!").casefold()


def _claim_source(fact: HistoricalFact) -> ClaimSource:
    return ClaimSource(
        source_kind=fact.source_kind,
        encounter_id=fact.encounter_id,
        intake_id=fact.intake_id,
        document_id=fact.document_id,
        recorded_at=fact.recorded_at,
    )


class HistoricalFactNormalizer:
    """Ranks facts and groups those describing the same clinical concept.

    Temporal rules (never violated):

    * a fact with a source date participates in ranking;
    * a fact without one is ``unknown`` and is **never** given a date;
    * if any fact in a group is undated, the whole group is ``unknown``, because
      the ordering cannot be established;
    * otherwise the newest recording is ``current`` and the rest ``superseded``;
    * facts recorded at the same instant are all ``current`` - nothing breaks
      the tie, and list order is explicitly ignored.
    """

    def normalize(self, facts: Sequence[HistoricalFact]) -> dict[str, tuple[HistoricalFact, ...]]:
        grouped: dict[str, list[HistoricalFact]] = {}
        for fact in facts:
            grouped.setdefault(semantic_group(fact.field), []).append(fact)
        return {group: tuple(self._rank(items)) for group, items in grouped.items()}

    @staticmethod
    def _rank(items: Sequence[HistoricalFact]) -> list[HistoricalFact]:
        if not items:
            return []
        undated = [item for item in items if item.recorded_at is None]
        if undated:
            newest: datetime | None = None
        else:
            newest = max(item.recorded_at for item in items if item.recorded_at is not None)

        ranked: list[HistoricalFact] = []
        for item in items:  # deliberately NOT sorted: order is not chronology
            if newest is None:
                status = HistoricalFactStatus.UNKNOWN
            elif item.recorded_at == newest:
                status = HistoricalFactStatus.CURRENT
            else:
                status = HistoricalFactStatus.SUPERSEDED
            ranked.append(item.model_copy(update={"status": status}))
        return ranked


class InformationGapAnalyzer:
    """Derives why each field is absent, deterministically.

    Priority, applied in order (a later rule never overrides an earlier one):

    1. a non-empty value            -> resolved, no gap
    2. ``IntakeDecline("skipped")`` -> ``DECLINED``
    3. ``IntakeDecline(reason="unavailable")`` -> ``UNAVAILABLE``
    4. field never asked            -> ``NOT_ASKED``
    5. asked, nothing established   -> ``UNKNOWN``

    Record-level gaps (``origin=record``) describe facts the record simply does
    not establish; they are always ``UNKNOWN``, never ``NOT_ASKED``, because no
    one failed to ask.
    """

    def analyze(
        self,
        *,
        fields: Sequence[str],
        known: Mapping[str, object],
        asked: Sequence[str] = (),
        declines: Sequence[Mapping[str, object]] = (),
        record_fields: Sequence[str] = (),
    ) -> tuple[InformationGap, ...]:
        asked_targets = {str(item) for item in asked}
        declined: dict[str, InformationGapStatus] = {}
        for item in declines:
            target = str(item.get("targets_field") or "")
            reason = str(item.get("reason") or "skipped")
            status = (
                InformationGapStatus.UNAVAILABLE
                if reason == "unavailable"
                else InformationGapStatus.DECLINED
            )
            # A later explicit "unavailable" is the stronger statement, but a
            # duplicate declaration never changes an already-established state.
            declined.setdefault(target, status)

        gaps: list[InformationGap] = []
        for field in fields:
            value = known.get(field)
            if value is not None and str(value).strip():
                continue
            if field in declined:
                gaps.append(
                    InformationGap(
                        field=field,
                        status=declined[field],
                        origin=InformationGapOrigin.INTAKE,
                        detail="Recorded by the interviewer as not provided.",
                    )
                )
            elif field in asked_targets:
                gaps.append(
                    InformationGap(
                        field=field,
                        status=InformationGapStatus.UNKNOWN,
                        origin=InformationGapOrigin.INTAKE,
                        detail="Asked, but the answer does not establish this fact.",
                    )
                )
            else:
                gaps.append(
                    InformationGap(
                        field=field,
                        status=InformationGapStatus.NOT_ASKED,
                        origin=InformationGapOrigin.INTAKE,
                        detail="Not yet collected.",
                    )
                )

        for field in record_fields:
            if field in {gap.field for gap in gaps}:
                continue
            gaps.append(
                InformationGap(
                    field=field,
                    status=InformationGapStatus.UNKNOWN,
                    origin=InformationGapOrigin.RECORD,
                    detail="No recorded entry establishes this fact.",
                )
            )
        return tuple(gaps)


def _copies_recorded_fact(
    classification: FactClassification,
    claim: object,
    fact: HistoricalFact | None,
    conflicted: set[str],
) -> bool:
    """A grammar-unreadable claim whose value is exactly an authorized, unconflicted fact."""
    if classification.verdict is FactVerdict.SUPPORTED:
        return False
    if classification.reason not in VERBATIM_RESCUABLE or fact is None:
        return False
    group = semantic_group(fact.field)
    claim_field = getattr(claim, "field", ClaimedFactField.OTHER)
    claim_group = semantic_group(str(getattr(claim_field, "value", claim_field)))
    same_field = (
        claim_field is ClaimedFactField.OTHER
        or claim_group == group
        or claim_group in ALSO_STATED_AS.get(group, frozenset())
    )
    return same_field and group not in conflicted


class SummaryClaimValidator:
    """Decides which generated claims may be presented as clinical fact.

    Every model-generated claim passes through the existing grounding cascade
    (``classify_fact``) against the authorized evidence. Only ``SUPPORTED``
    claims survive; everything else is retained with its verdict and reason so
    nothing is silently lost and nothing unsupported is ever shown as fact.
    """

    def validate(
        self,
        claims: Sequence[object],
        *,
        evidence: FactEvidence,
        facts: Sequence[HistoricalFact] = (),
        conflicted_fields: Sequence[str] = (),
    ) -> tuple[tuple[SummaryClaim, ...], tuple[SummaryClaim, ...]]:
        """Return ``(supported, dropped)`` for the supplied claims.

        A claim the assertion grammar cannot read is still supported when its
        value is exactly an authorized fact of the same field (AUD-010: the
        recorded "Penicillin (rash)" was dropped as unverifiable). Conflicted
        fields, contradictions and unauthorized sources are never rescued.
        """

        by_value: dict[str, HistoricalFact] = {}
        for fact in facts:
            by_value.setdefault(_value_key(fact.value), fact)
        conflicted = {semantic_group(item) for item in conflicted_fields}

        supported: list[SummaryClaim] = []
        dropped: list[SummaryClaim] = []
        for claim in claims:
            classification = classify_fact(claim, evidence)
            value = str(getattr(claim, "value", ""))
            recorded = by_value.get(_value_key(value))
            if _copies_recorded_fact(classification, claim, recorded, conflicted):
                classification = FactClassification(
                    FactVerdict.SUPPORTED, VerdictReason.ESTABLISHED
                )
            summary_claim = SummaryClaim(
                field=getattr(claim, "field", ClaimedFactField.OTHER),
                value=value,
                source_id=getattr(claim, "source_id", None),
                verdict=classification.verdict,
                verdict_reason=classification.reason,
                evidence_refs=self._refs_for(claim, evidence),
                provenance=(_claim_source(recorded),) if recorded is not None else (),
                status=recorded.status if recorded is not None else HistoricalFactStatus.UNKNOWN,
            )
            if classification.verdict is FactVerdict.SUPPORTED:
                supported.append(summary_claim)
            else:
                dropped.append(summary_claim)
        return tuple(supported), tuple(dropped)

    @staticmethod
    def ground_narrative(
        text: str,
        *,
        evidence: FactEvidence,
        facts: Sequence[HistoricalFact],
        conflicted_fields: Sequence[str] = (),
    ) -> tuple[str, int]:
        """Keep only narrative sentences the record supports (AUD-010).

        The narrative used to be shown exactly as generated, so it could state
        what the claim list had just rejected. A sentence survives when the
        assertion cascade supports it or it restates one whole authorized fact
        (optionally under its own field label). Returns ``(kept_text, withheld)``.
        """

        conflicted = {semantic_group(item) for item in conflicted_fields}
        entries: list[tuple[str, str]] = []
        for fact in facts:
            group = semantic_group(fact.field)
            if group in conflicted:
                continue
            entries.append((fact.field, fact.value))
            # "History: <recorded diagnosis>" restates the same entry (see ALSO_STATED_AS).
            entries.extend((label, fact.value) for label in sorted(ALSO_STATED_AS.get(group, ())))
        kept: list[str] = []
        withheld = 0
        for sentence in split_claims(text):
            if classify_text(sentence, evidence).is_supported or restates_record_entry(
                sentence, entries
            ):
                kept.append(sentence)
            else:
                withheld += 1
        separator = "\n" if "\n" in text.strip() else " "
        return separator.join(kept), withheld

    @staticmethod
    def _refs_for(claim: object, evidence: FactEvidence) -> tuple[str, ...]:
        """Evidence references matching this claim's concept and field."""

        units = analyze_claim(claim)
        concepts = {unit.concept for unit in units}
        fields = {unit.field for unit in units}
        refs = {
            item.source_ref
            for item in evidence.assertions
            if item.concept in concepts and item.field in fields
        }
        return tuple(sorted(refs)) if refs else ()


class ConflictAnalyzer:
    """Finds divergent values for one clinical concept.

    Deterministic and deliberately silent about *why*. The output states what
    was documented, when, and by whom - never which record is "true" and never
    a clinical explanation.

    Temporal ordering is used **only** to populate ``newer_value`` /
    ``older_value``. It never suppresses the conflict: a newer recording does
    not erase the historical divergence, so every distinct established value in
    the group stays represented.
    """

    def analyze(
        self, grouped: Mapping[str, Sequence[HistoricalFact]]
    ) -> tuple[SummaryConflict, ...]:
        conflicts: list[SummaryConflict] = []
        for group in sorted(grouped):
            items = list(grouped[group])
            by_value: dict[str, list[HistoricalFact]] = {}
            for item in items:
                by_value.setdefault(_value_key(item.value), []).append(item)
            if len(by_value) < 2:
                continue

            all_dated = all(item.recorded_at is not None for item in items)
            newest = (
                max(
                    (item.recorded_at for item in items if item.recorded_at is not None),
                    default=None,
                )
                if all_dated
                else None
            )
            newer_value: str | None = None
            older_value: str | None = None
            if newest is not None:
                newer = [item for item in items if item.recorded_at == newest]
                older = [item for item in items if item.recorded_at != newest]
                # Newer/older only where the dates establish a single ordering.
                if len({item.value for item in newer}) == 1:
                    newer_value = newer[0].value
                if len({item.value for item in older}) == 1:
                    older_value = older[0].value

            conflicts.append(
                SummaryConflict(
                    field=group,
                    values=tuple(sorted({item.value for item in items})),
                    newer_value=newer_value,
                    older_value=older_value,
                    source_dates=tuple(item.recorded_at for item in items),
                    provenance=tuple(_claim_source(item) for item in items),
                )
            )
        return tuple(conflicts)
