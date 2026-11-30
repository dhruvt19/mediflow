"""The normative verdict cascade: claim -> :class:`FactClassification`.

A claimed fact is analyzed with the same bounded grammar as the evidence
(:func:`analyze_claim`) and every resulting unit is classified by the ordered
decision cascade below. :func:`classify_fact` is the normative definition of
which of the four verdicts applies. Import these names from
:mod:`app.llm.fact_assertion`, the public entry point.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, Literal

from app.llm.assertion_evidence import FactEvidence
from app.llm.assertion_grammar import analyze_text, make_concept, normalize_text
from app.llm.assertion_lexicon import FIELD_LEVEL_NEGATIONS
from app.llm.assertion_model import (
    ClaimAssertion,
    Concept,
    EvidenceAssertion,
    FactClassification,
    FactVerdict,
    Polarity,
    VerdictReason,
)
from app.llm.schemas import ClaimedFactField

__all__ = ["analyze_claim", "classify_fact", "classify_text"]

_Outcome = tuple[FactVerdict, VerdictReason]


def _claim_field(raw: Any) -> ClaimedFactField:
    if isinstance(raw, ClaimedFactField):
        return raw
    try:
        return ClaimedFactField(str(raw))
    except ValueError:
        return ClaimedFactField.OTHER


def analyze_claim(fact: Any) -> tuple[ClaimAssertion, ...]:
    """Analyze a claimed fact's value with the same grammar as the evidence."""

    field = _claim_field(getattr(fact, "field", "other"))
    value = str(getattr(fact, "value", ""))
    if normalize_text(value) in FIELD_LEVEL_NEGATIONS:
        # ``allergies: none`` is a denial of the whole field.
        return (
            ClaimAssertion(
                concept=make_concept([]), polarity=Polarity.NEGATED, field=field, value=None
            ),
        )
    analysis = analyze_text(value)
    # The original whole claim is retained when supported. A parsed fragment
    # must not authorize retaining quantities in a refused part of that claim.
    if analysis.unparsed:
        return ()
    return tuple(
        ClaimAssertion(
            concept=unit.concept,
            polarity=unit.polarity,
            field=field,
            value=unit.value,
            temporal_scope=unit.temporal_scope,
        )
        for unit in analysis.units
    )


# --- classification --------------------------------------------------------


def _field_compatible(
    assertion_field: ClaimedFactField | None, claim_field: ClaimedFactField
) -> bool:
    """A structured assertion matches only its own field; free text matches any."""

    return assertion_field is None or assertion_field is claim_field


def _same_concept(left: Concept, right: Concept) -> bool:
    """Concept identity: token-multiset equality after alias canonicalization.

    An empty/structural concept is **never** semantically equal to a concrete
    one. ``Concept.is_field_level`` marks a field-level *denial* (``allergies:
    none``), and that meaning belongs to the field, not to every concept that
    happens to share the field - treating it as a wildcard here let structural
    evidence support unrelated concrete claims. Field-level denial is matched
    explicitly, by field and polarity, in :func:`_relation` and the candidate
    rules below.
    """

    return left.canonical == right.canonical


def _relation(
    unit: ClaimAssertion, evidence: FactEvidence
) -> Literal["identical", "related", "unrelated"]:
    """Concept relation over the full authorized text, unparsed regions included."""

    if unit.concept.is_field_level:
        # A field-level denial is about its own field only.
        speaks_to_field = any(item.field is unit.field for item in evidence.assertions)
        return "identical" if speaks_to_field else "unrelated"
    if _identical_in_evidence(unit, evidence):
        return "identical"
    concepts = (*(item.concept for item in evidence.assertions), *evidence.unparsed)
    if any(concept.overlaps(unit.concept) for concept in concepts):
        return "related"
    return "unrelated"


def _identical_in_evidence(unit: ClaimAssertion, evidence: FactEvidence) -> bool:
    """Whether the evidence speaks to exactly this concrete claim concept."""

    if any(
        _same_concept(item.concept, unit.concept) and _field_compatible(item.field, unit.field)
        for item in evidence.assertions
    ):
        return True
    # A field-level *denial* (``allergies: none``) speaks to every concrete
    # claim about its own field, so it must reach the polarity check rather
    # than being reported as concept absence. This is the one legitimate use
    # of an empty concept, and it is gated on NEGATED polarity: an empty
    # POSITIVE assertion is structural noise and establishes nothing.
    if any(
        item.concept.is_field_level
        and item.polarity is Polarity.NEGATED
        and _field_compatible(item.field, unit.field)
        for item in evidence.assertions
    ):
        return True
    # A concept the grammar refused is still the same concept: it is identical
    # but uncheckable, which step 8 reports as U4 rather than as absence.
    return any(concept.canonical == unit.concept.canonical for concept in evidence.unparsed)


def _candidates(unit: ClaimAssertion, evidence: FactEvidence) -> list[EvidenceAssertion]:
    """Assertions that speak to this claim unit, including field-level denials."""

    if unit.concept.is_field_level:
        return [
            item
            for item in evidence.assertions
            if item.field is unit.field and item.temporal_scope is unit.temporal_scope
        ]
    found = [
        assertion
        for assertion in evidence.assertions
        if assertion.temporal_scope is unit.temporal_scope
        and _same_concept(assertion.concept, unit.concept)
        and _field_compatible(assertion.field, unit.field)
    ]
    found.extend(
        assertion
        for assertion in evidence.assertions
        if assertion.concept.is_field_level
        and assertion.polarity is Polarity.NEGATED
        and assertion.field is unit.field
        and assertion.temporal_scope is unit.temporal_scope
    )
    return found


def _nested(left: Concept, right: Concept) -> bool:
    """True when one concept's tokens contain the other's.

    Used **only** to decide whether two pieces of evidence speak about the same
    thing and therefore contradict each other. It is never used to grant
    support: containment can only make a verdict more conservative, never
    create a SUPPORTED result.
    """

    if left.is_field_level or right.is_field_level:
        return True
    return left.token_set <= right.token_set or right.token_set <= left.token_set


def _cluster(unit: ClaimAssertion, evidence: FactEvidence) -> list[EvidenceAssertion]:
    """Assertions that speak about the same thing as this claim unit.

    Identity **or** lexical nesting: if the record says both ``allergic to
    penicillin`` and ``no known penicillin allergy`` those are two statements
    about one allergy and must not be silently resolved in the claim's favour.

    Original R4 pools authorized assertions without temporal partitioning.
    Different historical/current values may be clinically valid observations;
    U3 means this evaluator declines to adjudicate their relationship, not that
    it has established a clinical contradiction. Temporal compatibility limits
    support candidates in _candidates only, never this conflict set.
    """

    if unit.concept.is_field_level:
        return [item for item in evidence.assertions if item.field is unit.field]
    found = [
        assertion
        for assertion in evidence.assertions
        if _field_compatible(assertion.field, unit.field)
        and _nested(assertion.concept, unit.concept)
    ]
    found.extend(
        assertion
        for assertion in evidence.assertions
        if assertion.concept.is_field_level
        and assertion.polarity is Polarity.NEGATED
        and assertion.field is unit.field
    )
    return found


def _in_conflict(candidates: list[EvidenceAssertion]) -> bool:
    """Conservative conflict policy: no precedence is applied, ever."""

    if len(candidates) < 2:
        return False
    if len({item.polarity for item in candidates}) > 1:
        return True
    values = {item.value.key for item in candidates if item.value is not None}
    return len(values) > 1


def _only_unparsed(unit: ClaimAssertion, evidence: FactEvidence) -> bool:
    """True when the concept exists only inside text the grammar refused."""

    if any(_same_concept(item.concept, unit.concept) for item in evidence.assertions):
        return False
    return any(concept.canonical == unit.concept.canonical for concept in evidence.unparsed)


def _value_compatible(item: EvidenceAssertion, unit: ClaimAssertion) -> bool:
    if unit.value is None:
        return True
    return item.value is None or item.value.key == unit.value.key


def _classify_unit(unit: ClaimAssertion, evidence: FactEvidence) -> _Outcome:
    """Steps 5-13 of the normative cascade for one claim unit."""

    relation = _relation(unit, evidence)
    if relation == "unrelated":
        return FactVerdict.UNSUPPORTED, VerdictReason.CONCEPT_ABSENT  # 5 S2
    if relation == "related":
        return FactVerdict.UNVERIFIABLE, VerdictReason.CONCEPT_RELATED  # 6 U2

    if _in_conflict(_cluster(unit, evidence)):
        return FactVerdict.UNVERIFIABLE, VerdictReason.CONFLICTING_EVIDENCE  # 7 U3

    return _classify_candidates(unit, evidence)  # 8-13


def _classify_candidates(unit: ClaimAssertion, evidence: FactEvidence) -> _Outcome:
    """Steps 8-13: what the evidence about this very concept establishes."""

    candidates = _candidates(unit, evidence)
    if not candidates or _only_unparsed(unit, evidence):
        return FactVerdict.UNVERIFIABLE, VerdictReason.OUT_OF_GRAMMAR  # 8 U4
    if any(item.polarity is Polarity.UNCERTAIN for item in candidates):
        return FactVerdict.UNVERIFIABLE, VerdictReason.UNCERTAIN_EVIDENCE  # 9 U5

    valued = [item.value for item in candidates if item.value is not None]
    if unit.value is not None and not valued:
        return FactVerdict.UNVERIFIABLE, VerdictReason.VALUE_NOT_ESTABLISHED  # 10 U6
    if unit.value is not None and all(item.key != unit.value.key for item in valued):
        return FactVerdict.CONTRADICTED, VerdictReason.VALUE_CONFLICT  # 11

    on_value = [item for item in candidates if _value_compatible(item, unit)]
    opposing = [item for item in on_value if item.polarity is not unit.polarity]
    if opposing:
        return FactVerdict.CONTRADICTED, VerdictReason.POLARITY  # 12
    return FactVerdict.SUPPORTED, VerdictReason.ESTABLISHED  # 13


#: Aggregation across the units of one claimed fact. A claim is only supported
#: when every unit is; an absent unit outranks an unverifiable one because a
#: plain absence of support is a stronger defect than an uncheckable one.
_UNIT_RANK: Mapping[FactVerdict, int] = {
    FactVerdict.SUPPORTED: 0,
    FactVerdict.UNVERIFIABLE: 1,
    FactVerdict.UNSUPPORTED: 2,
    FactVerdict.CONTRADICTED: 3,
}


def _worst_unit(units: Iterable[ClaimAssertion], evidence: FactEvidence) -> _Outcome:
    """The most severe unit outcome; the first one wins a tie."""

    return max(
        (_classify_unit(unit, evidence) for unit in units),
        key=lambda item: _UNIT_RANK[item[0]],
    )


def classify_fact(
    fact: Any,
    evidence: FactEvidence,
    *,
    contradictions: set[str] | frozenset[str] = frozenset(),
) -> FactClassification:
    """Classify one claimed fact. Implements the normative cascade exactly."""

    text = str(getattr(fact, "value", ""))
    folded = text.strip().casefold()

    # 1. Dataset-declared contradiction marker is explicit ground truth.
    if any(folded == marker or (marker and marker in folded) for marker in contradictions):
        return FactClassification(FactVerdict.CONTRADICTED, VerdictReason.OVERRIDE)

    # 2. An empty claim asserts nothing and can never be supported.
    if not folded:
        return FactClassification(FactVerdict.UNSUPPORTED, VerdictReason.EMPTY_CLAIM_VALUE)

    # 3. Nothing to check against at all.
    if not evidence.assertions:
        return FactClassification(FactVerdict.UNVERIFIABLE, VerdictReason.NO_EVIDENCE)

    # 4. Unresolvable provenance loses before any content comparison.
    source_id = str(getattr(fact, "source_id", "") or "")
    if source_id and source_id not in evidence.authorized_source_ids:
        return FactClassification(FactVerdict.UNSUPPORTED, VerdictReason.UNAUTHORIZED_SOURCE)

    units = analyze_claim(fact)
    if not units:
        return FactClassification(FactVerdict.UNVERIFIABLE, VerdictReason.OUT_OF_GRAMMAR)

    verdict, reason = _worst_unit(units, evidence)
    return FactClassification(verdict, reason)


def classify_text(text: str, evidence: FactEvidence) -> FactClassification:
    """Check prose with the existing grammar and assertion verdict cascade.

    Section prose has no structured field: only concrete assertion units are
    checked, not structural subjects such as ``the patient``. Unlike a bounded
    structured fact, a section may mix parsed and unparsed sentences. Refused
    text makes the whole section indeterminate; a supported fragment must never
    license retaining an unchecked remainder. Existing fact semantics and the
    assertion lexicon remain unchanged.
    """
    if not text.strip():
        return FactClassification(FactVerdict.UNSUPPORTED, VerdictReason.EMPTY_CLAIM_VALUE)
    if not evidence.assertions:
        return FactClassification(FactVerdict.UNVERIFIABLE, VerdictReason.NO_EVIDENCE)
    analysis = analyze_text(text)
    units = tuple(
        ClaimAssertion(
            unit.concept, unit.polarity, ClaimedFactField.OTHER, unit.value, unit.temporal_scope
        )
        for unit in analysis.units
        if not unit.concept.is_field_level
    )
    if not units:
        return FactClassification(FactVerdict.UNVERIFIABLE, VerdictReason.OUT_OF_GRAMMAR)
    verdict, reason = _worst_unit(units, evidence)
    if analysis.unparsed and verdict is FactVerdict.SUPPORTED:
        return FactClassification(FactVerdict.UNVERIFIABLE, VerdictReason.OUT_OF_GRAMMAR)
    return FactClassification(verdict, reason)
