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
    FactEvidence,
    FactVerdict,
    analyze_claim,
    classify_fact,
)
from app.llm.schemas import ClaimedFactField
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


def semantic_group(field: str) -> str:
    """The clinical concept a field name belongs to."""

    folded = field.strip().casefold()
    for group, keys in SEMANTIC_GROUPS.items():
        if folded in keys:
            return group
    return folded or _DEFAULT_GROUP


def _value_key(value: str) -> str:
    """Canonical form of a fact value, for "is this the same value?".

    Whitespace- and case-insensitive so ``metformin 500 mg`` and
    ``metformin 500mg`` compare equal while ``X`` and ``Y`` do not. Deliberately
    conservative: when in doubt two values are treated as *different*, which can
    only surface a conflict, never hide one.
    """

    return "".join(value.split()).casefold()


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
    ) -> tuple[tuple[SummaryClaim, ...], tuple[SummaryClaim, ...]]:
        """Return ``(supported, dropped)`` for the supplied claims."""

        by_value: dict[str, HistoricalFact] = {}
        for fact in facts:
            by_value.setdefault(fact.value.strip().casefold(), fact)

        supported: list[SummaryClaim] = []
        dropped: list[SummaryClaim] = []
        for claim in claims:
            classification = classify_fact(claim, evidence)
            value = str(getattr(claim, "value", ""))
            fact = by_value.get(value.strip().casefold())
            summary_claim = SummaryClaim(
                field=getattr(claim, "field", ClaimedFactField.OTHER),
                value=value,
                source_id=getattr(claim, "source_id", None),
                verdict=classification.verdict,
                verdict_reason=classification.reason,
                evidence_refs=self._refs_for(claim, evidence),
                provenance=(_claim_source(fact),) if fact is not None else (),
                status=fact.status if fact is not None else HistoricalFactStatus.UNKNOWN,
            )
            if classification.verdict is FactVerdict.SUPPORTED:
                supported.append(summary_claim)
            else:
                dropped.append(summary_claim)
        return tuple(supported), tuple(dropped)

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
