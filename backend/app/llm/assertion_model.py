"""Immutable value objects of deterministic fact classification.

The vocabulary shared by the bounded grammar (:mod:`app.llm.assertion_grammar`),
the evidence index (:mod:`app.llm.assertion_evidence`) and the verdict cascade
(:mod:`app.llm.assertion_cascade`). Import these names from
:mod:`app.llm.fact_assertion`, the public entry point.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Literal

from app.llm.schemas import ClaimedFactField

__all__ = [
    "AssertionUnit",
    "ClaimAssertion",
    "Concept",
    "EvidenceAssertion",
    "FactAssertionError",
    "FactClassification",
    "FactVerdict",
    "Polarity",
    "TemporalScope",
    "TextAnalysis",
    "ValueSignature",
    "VerdictReason",
]


class FactAssertionError(ValueError):
    """Raised when an assertion cannot be built from the supplied evidence."""


class Polarity(str, Enum):
    """Whether an assertion affirms, denies, or leaves open its concept."""

    POSITIVE = "positive"
    NEGATED = "negated"
    UNCERTAIN = "uncertain"


class TemporalScope(str, Enum):
    """Explicit text scope; unspecified evidence establishes no currentness."""

    UNSPECIFIED = "unspecified"
    HISTORICAL = "historical"
    CURRENT = "current"


class FactVerdict(str, Enum):
    """The four-valued grounding verdict. Mirrors ``ClaimStatus`` across the
    module boundary: ``app.llm`` must not depend on ``app.evaluation``."""

    SUPPORTED = "supported"
    CONTRADICTED = "contradicted"
    UNVERIFIABLE = "unverifiable"
    UNSUPPORTED = "unsupported"


class VerdictReason(str, Enum):
    """Why a verdict was reached. One code per cascade step, so two steps can
    never silently overlap."""

    OVERRIDE = "override"  #  1 dataset-declared contradiction marker
    EMPTY_CLAIM_VALUE = "S3"  #  2
    NO_EVIDENCE = "U1"  #  3
    UNAUTHORIZED_SOURCE = "S1"  #  4
    CONCEPT_ABSENT = "S2"  #  5
    CONCEPT_RELATED = "U2"  #  6
    CONFLICTING_EVIDENCE = "U3"  #  7
    OUT_OF_GRAMMAR = "U4"  #  8
    UNCERTAIN_EVIDENCE = "U5"  #  9
    VALUE_NOT_ESTABLISHED = "U6"  # 10
    VALUE_CONFLICT = "value_conflict"  # 11
    POLARITY = "polarity"  # 12
    ESTABLISHED = "supported"  # 13


@dataclass(frozen=True, slots=True)
class Concept:
    """A normalized clinical concept: a multiset of content tokens.

    Equality is token-multiset equality after canonical alias resolution - never
    containment. ``penicillin allergy`` equals ``allergy penicillin`` and the
    alias ``high blood pressure``, and does **not** equal ``allergy``.
    """

    tokens: tuple[str, ...]
    canonical: tuple[str, ...]

    @property
    def is_field_level(self) -> bool:
        """True for a field-level negation, which denies the whole field."""

        return not self.tokens

    @property
    def token_set(self) -> frozenset[str]:
        return frozenset(self.tokens)

    def overlaps(self, other: Concept) -> bool:
        return bool(self.token_set & other.token_set)


@dataclass(frozen=True, slots=True)
class ValueSignature:
    """A measured value attached to a concept: ``500 mg``, ``13.1 g/dL``."""

    number: str
    unit: str

    @property
    def key(self) -> tuple[str, str]:
        return (self.number, self.unit)

    def __str__(self) -> str:
        return f"{self.number} {self.unit}".strip()


@dataclass(frozen=True, slots=True)
class AssertionUnit:
    """One polarity-bearing mention extracted from text."""

    concept: Concept
    polarity: Polarity
    value: ValueSignature | None = None
    temporal_scope: TemporalScope = TemporalScope.UNSPECIFIED


@dataclass(frozen=True, slots=True)
class EvidenceAssertion:
    """One assertion carried by authorized evidence."""

    concept: Concept
    polarity: Polarity
    field: ClaimedFactField | None
    value: ValueSignature | None
    source_ref: str
    source_kind: Literal["structured_field", "free_text"]
    temporal_scope: TemporalScope = TemporalScope.UNSPECIFIED


@dataclass(frozen=True, slots=True)
class ClaimAssertion:
    """One polarity-bearing unit of a claimed fact."""

    concept: Concept
    polarity: Polarity
    field: ClaimedFactField
    value: ValueSignature | None
    temporal_scope: TemporalScope = TemporalScope.UNSPECIFIED


@dataclass(frozen=True, slots=True)
class TextAnalysis:
    """What the bounded grammar could and could not extract from one text."""

    units: tuple[AssertionUnit, ...]
    unparsed: frozenset[Concept]

    # Concept normalization intentionally discards subject/cue words. Retain
    # the evidence-domain decision separately so that matching concepts cannot
    # turn a statement about an individual into general knowledge.
    requires_patient_evidence: bool = True


@dataclass(frozen=True, slots=True)
class FactClassification:
    """The verdict plus the cascade step that produced it."""

    verdict: FactVerdict
    reason: VerdictReason

    @property
    def is_supported(self) -> bool:
        return self.verdict is FactVerdict.SUPPORTED
