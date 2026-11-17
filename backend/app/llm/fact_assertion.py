"""Deterministic clinical assertion extraction and fact classification.

This module answers one question - *does the authorized evidence establish a
claimed fact?* - with a four-valued verdict, using only deterministic rules.
There is no model inference, no network access, no randomness and no hidden
mutable state: the same input always produces the same verdict.

Pipeline
--------
``text`` -> :func:`analyze_text` -> assertion units + unparsed concepts
``records`` -> :class:`FactEvidence.from_records` -> indexed assertions
claim -> :func:`classify_fact` -> :class:`FactClassification`

The grammar supported by :func:`analyze_text` is deliberately bounded. Text
outside it yields **no** assertions, so a claim resting on it fails closed to
UNVERIFIABLE rather than being guessed at. See
:mod:`app.llm.assertion_lexicon` for the closed vocabulary.

Status semantics (normative)
----------------------------
``SUPPORTED``
    the authorized evidence positively establishes the claim.
``CONTRADICTED``
    the authorized evidence explicitly negates the claim or states an
    incompatible value.
``UNVERIFIABLE``
    the evidence does not establish support **or** contradiction.
``UNSUPPORTED``
    the claim lacks authorized support: unresolvable provenance, or the concept
    is simply absent from a non-empty authorized evidence set.

The ordered decision cascade implemented by :func:`classify_fact` is the
normative definition of which of the four applies.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from typing import Any, Literal

from app.llm.assertion_lexicon import (
    ABBREVIATIONS,
    ABSENT_STATE_MAP,
    ASSERTION_CUES,
    ASSERTION_LEXICON_VERSION,
    DIRECTIVE_HEADS,
    DIRECTIVE_REPORTS,
    FIELD_LEVEL_NEGATIONS,
    NEGATION_CUES,
    PSEUDO_NEGATIONS,
    SAFE_ALIASES,
    STOPWORDS,
    STRUCTURAL_TOKENS,
    UNCERTAINTY_CUES,
    UNIT_TOKENS,
    UNPARSEABLE_TRIGGERS,
)
from app.llm.schemas import ClaimedFactField

__all__ = [
    "ASSERTION_LEXICON_VERSION",
    "AssertionUnit",
    "ClaimAssertion",
    "Concept",
    "EvidenceAssertion",
    "FactAssertionError",
    "FactClassification",
    "FactEvidence",
    "FactVerdict",
    "ParsedSourceRef",
    "Polarity",
    "TextAnalysis",
    "TemporalScope",
    "ValueSignature",
    "analyze_text",
    "classify_fact",
    "classify_text",
    "document_source_ref",
    "encounter_reason_source_ref",
    "intake_source_ref",
    "parse_source_ref",
    "patient_source_ref",
]


class FactAssertionError(ValueError):
    """Raised when an assertion cannot be built from the supplied evidence."""


# --- immutable value objects -----------------------------------------------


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


_TEMPORAL_MARKERS: Mapping[str, TemporalScope] = {
    "prior": TemporalScope.HISTORICAL,
    "previous": TemporalScope.HISTORICAL,
    "historical": TemporalScope.HISTORICAL,
    "previously": TemporalScope.HISTORICAL,
    "past": TemporalScope.HISTORICAL,
    "current": TemporalScope.CURRENT,
    "currently": TemporalScope.CURRENT,
    "now": TemporalScope.CURRENT,
}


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


# --- normalization ---------------------------------------------------------

_TOKEN = re.compile(r"[^\w./%°+-]+", re.UNICODE)
_NUMERIC_ATOM = r"[+-]?\d+(?:\.\d+)?"
_NUMBER = re.compile(rf"^{_NUMERIC_ATOM}$")
_COMPOSITE = re.compile(rf"^{_NUMERIC_ATOM}/{_NUMERIC_ATOM}$")
_UNIT_SUFFIX = "|".join(
    re.escape(unit) for unit in sorted(UNIT_TOKENS, key=lambda unit: (-len(unit), unit))
)
_COMPACT_VALUE = re.compile(rf"^({_NUMERIC_ATOM})({_UNIT_SUFFIX})$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_YEAR = re.compile(r"^\d{4}$")


def _normalize(text: str) -> str:
    """Casefold and unify separators/spacing without deleting clinical text."""

    folded = unicodedata.normalize("NFKC", text).casefold()
    return " ".join(
        folded.replace("\u2013", "-").replace("\u2014", "-").replace("\u2212", "-").split()
    )


def _split_tokens(text: str) -> list[str]:
    tokens: list[str] = []
    for token in _TOKEN.split(text):
        if not token:
            continue
        compact = _COMPACT_VALUE.fullmatch(token)
        tokens.extend(compact.groups() if compact else (token,))
    return tokens


def _has_ambiguous_numeric_token(text: str) -> bool:
    """Refuse numeric-looking forms outside the shared grammar before splitting sentences."""
    for token in _TOKEN.split(text):
        candidate = token.removesuffix(".")
        if not candidate or not (candidate[0].isdigit() or candidate[0] in "+-."):
            continue
        if not any(character.isdigit() for character in candidate):
            continue
        if not any(
            pattern.fullmatch(candidate) for pattern in (_NUMBER, _COMPOSITE, _COMPACT_VALUE, _DATE)
        ):
            return True
    return False


def _content_tokens(tokens: list[str]) -> list[str]:
    kept: list[str] = []
    for token in tokens:
        expanded = ABBREVIATIONS.get(token, token)
        for piece in expanded.split():
            if (
                piece in STOPWORDS
                or piece in STRUCTURAL_TOKENS
                or piece in UNIT_TOKENS
                or piece in _TEMPORAL_MARKERS
            ):
                continue
            kept.append(piece)
    return kept


def _concept(tokens: list[str]) -> Concept:
    ordered = tuple(sorted(_content_tokens(tokens)))
    return Concept(tokens=ordered, canonical=_ALIAS_CANONICAL.get(ordered, ordered))


def _phrase_tokens(phrase: str) -> tuple[str, ...]:
    return tuple(sorted(_content_tokens(_split_tokens(_normalize(phrase)))))


#: Longest-match-first ordering. Multi-word cues must precede their prefixes.
_ALL_CUES: tuple[tuple[str, Polarity], ...] = tuple(
    sorted(
        [
            *((cue, Polarity.NEGATED) for cue in NEGATION_CUES),
            *((cue, Polarity.POSITIVE) for cue in ASSERTION_CUES),
            *((cue, Polarity.UNCERTAIN) for cue in UNCERTAINTY_CUES),
        ],
        key=lambda item: (-len(item[0].split()), -len(item[0])),
    )
)

#: ``token tuple -> canonical token tuple`` built from the reviewed alias classes.
#: Alias groups are explicit equivalences, not containment: ``high blood
#: pressure`` and ``hypertension`` are one concept, ``allergy`` is not part of
#: ``penicillin allergy``.
_ALIAS_CANONICAL: Mapping[tuple[str, ...], tuple[str, ...]] = {
    tokens: min(_phrase_tokens(phrase) for phrase in group)
    for group in SAFE_ALIASES
    for tokens in {_phrase_tokens(phrase) for phrase in group}
}


# --- bounded grammar -------------------------------------------------------


def _cue_at(tokens: list[str], index: int) -> tuple[Polarity, int] | None:
    """Longest cue match beginning at ``index``. Pseudo-negations are refused."""

    for cue, polarity in _ALL_CUES:
        words = cue.split()
        if tokens[index : index + len(words)] == words:
            if polarity is Polarity.NEGATED and _is_pseudo_negation(tokens, index):
                return None
            return polarity, index + len(words)
    return None


def _is_pseudo_negation(tokens: list[str], index: int) -> bool:
    window = " ".join(tokens[index : index + 4])
    return any(window.startswith(cue) for cue in PSEUDO_NEGATIONS)


def _is_trigger(tokens: list[str]) -> bool:
    return any(token in UNPARSEABLE_TRIGGERS for token in tokens)


def _extract_values(tokens: list[str]) -> tuple[list[str], tuple[ValueSignature, ...]]:
    """Split concept tokens from every value signature in the token run.

    A bare number becomes a value only when it carries a unit, forms an ``N/N``
    pair, or is a multi-digit or fractional quantity. A single small integer is
    a concept token: in ``type 2 diabetes`` the ``2`` is part of the concept.
    """

    concept: list[str] = []
    values: list[ValueSignature] = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if _NUMBER.match(token):
            unit = ""
            if index + 1 < len(tokens) and tokens[index + 1] in UNIT_TOKENS:
                unit = tokens[index + 1]
                index += 1
            # A four-digit bare number with no unit is a year or an identifier,
            # not a measurement. ``1000 mg`` is a measurement.
            is_year = not unit and _YEAR.match(token)
            is_date = not unit and _DATE.match(token)
            is_quantity = (
                bool(unit)
                or token.startswith(("+", "-"))
                or "." in token
                or (len(token) >= 2 and not is_year)
            )
            if is_year or is_date:
                concept.append(token)
            elif is_quantity:
                values.append(ValueSignature(number=token, unit=unit))
            elif not is_quantity:
                concept.append(token)
            index += 1
            continue
        if _COMPOSITE.match(token):
            values.append(ValueSignature(number=token, unit=""))
            index += 1
            continue
        if _DATE.match(token) or _YEAR.match(token):
            concept.append(token)
            index += 1
            continue
        concept.append(token)
        index += 1
    return concept, tuple(values)


def _sentence_runs(text: str) -> list[str]:
    """Split outside quoted spans, never on a decimal point.

    ``haemoglobin 13.1 g/dL`` is one sentence; ``asthma.`` ends one.
    A command's quoted complement can contain terminators without becoming
    independent evidence. Apostrophes within words do not open quotations.
    An unclosed quotation retains its scope through the end of the text.
    """
    boundary = re.compile(
        r'"[^"]*(?:"|$)|\u201c[^\u201d]*(?:\u201d|$)'
        r"|(?<!\w)'(?:[^']|'(?=\w))*(?:'(?!\w)|$)"
        r"|(?<!\w)\u2018(?:[^\u2019]|\u2019(?=\w))*(?:\u2019(?!\w)|$)"
        r"|[!?;]+|(?<!\d)\.|\.(?!\d)"
    )
    runs: list[str] = []
    start = 0
    for match in boundary.finditer(text):
        if match.group()[0] in "\"'\u201c\u2018":
            continue
        if text[start : match.start()].strip():
            runs.append(text[start : match.start()])
        start = match.end()
    if text[start:].strip():
        runs.append(text[start:])
    return runs


def _temporal_scope(tokens: list[str]) -> TemporalScope | None:
    """Refuse conflicting markers rather than infer local temporal associations."""
    scopes = {_TEMPORAL_MARKERS[token] for token in tokens if token in _TEMPORAL_MARKERS}
    if len(scopes) > 1:
        return None
    return next(iter(scopes), TemporalScope.UNSPECIFIED)


def _is_directive(sentence: str, tokens: list[str]) -> bool:
    """Refuse command clauses before extracting any embedded clinical cue.

    A base-form verb at a clause head, optionally polite/negative/modal, is
    not an assertion. Quotation/colon boundaries and reported infinitives
    retain the same speech act. Ordinary subject-led reports are unaffected.
    Ambiguous commands are withheld rather than interpreted as evidence.
    """
    clauses = [tokens]
    clauses.extend(
        _split_tokens(part) for part in re.split(r"""[:"'\u201c\u201d\u2018\u2019]""", sentence)[1:]
    )
    for clause in clauses:
        head = list(clause)
        if head[:1] == ["please"]:
            head = head[1:]
        if head[:2] in (["do", "not"], ["don", "t"]):
            head = head[2:]
        if head[:1] == ["never"]:
            head = head[1:]
        if head[:1] == ["you"] and len(head) > 1 and head[1] in {"must", "should", "shall"}:
            head = head[2:]
        if head and head[0] in DIRECTIVE_HEADS:
            return True
    # A reported command can omit the base-form head: "was told to have
    # diabetes" is not evidence either. No assertion inside this complement
    # is extracted, including lexicalised absence such as "afebrile".
    return any(
        token in DIRECTIVE_REPORTS and {"to", "that"}.intersection(tokens[index + 1 :])
        for index, token in enumerate(tokens)
    )


#: Coordinators. A coordinator splits a cue's complement into separate noun
#: phrases; it never opens a new polarity scope.
_COORDINATORS: frozenset[str] = frozenset({"and", "or", "nor", "as", "well", "plus"})


def _scopes(tokens: list[str]) -> list[tuple[Polarity, list[list[str]], bool]]:
    """Split one sentence's tokens into ``(polarity, noun phrases, parsed)``.

    A scope opens at a cue and closes at the next cue or the end of the
    sentence. Its complement is split at coordinators into separate noun
    phrases, so ``denies chest pain and shortness of breath`` denies both and
    nothing beyond. A cue-less sentence is one POSITIVE scope.
    """

    if not tokens:
        return []
    if _is_trigger(tokens):
        return [(Polarity.POSITIVE, [tokens], False)]
    starts: list[tuple[int, Polarity, int]] = []
    index = 0
    while index < len(tokens):
        match = _cue_at(tokens, index)
        if match is not None:
            polarity, end = match
            starts.append((index, polarity, end))
            index = end
            continue
        index += 1
    if not starts:
        return [(Polarity.POSITIVE, _noun_phrases(tokens), True)]
    scopes: list[tuple[Polarity, list[list[str]], bool]] = []
    head = tokens[: starts[0][0]]
    if head:
        scopes.append((Polarity.POSITIVE, _noun_phrases(head), True))
    for position, (_start, polarity, end) in enumerate(starts):
        stop = starts[position + 1][0] if position + 1 < len(starts) else len(tokens)
        complement = tokens[end:stop]
        # A cue with an empty complement - a cue at the end of the sentence, or
        # one cue immediately followed by another - is uncontrolled nesting.
        # Refuse the whole sentence rather than guess which cue governs what.
        if not complement:
            return [(Polarity.POSITIVE, [tokens], False)]
        if any(_cue_at(complement, i) is not None for i in range(len(complement))):
            return [(Polarity.POSITIVE, [tokens], False)]
        scopes.append((polarity, _noun_phrases(complement), True))
    return scopes


def _noun_phrases(tokens: list[str]) -> list[list[str]]:
    """Split a complement at coordinators into separate noun phrases."""

    phrases: list[list[str]] = [[]]
    for token in tokens:
        if token in _COORDINATORS or token == ",":
            if phrases[-1]:
                phrases.append([])
            continue
        phrases[-1].append(token)
    return [phrase for phrase in phrases if phrase]


def _absent_states(tokens: list[str]) -> tuple[list[AssertionUnit], list[str]]:
    """Lexicalised absent-states: ``afebrile`` denies both ``fever`` and ``febrile``.

    Explicit table entries only. Stripping ``a-``/``an-`` prefixes would be
    ambiguous, so an unlisted form is ordinary content.
    """

    units: list[AssertionUnit] = []
    remaining: list[str] = []
    for token in tokens:
        mapped = ABSENT_STATE_MAP.get(token)
        if mapped is None:
            remaining.append(token)
            continue
        for phrase in mapped:
            units.append(
                AssertionUnit(concept=_concept(_split_tokens(phrase)), polarity=Polarity.NEGATED)
            )
    return units, remaining


def _drop_pseudo_negations(tokens: list[str]) -> list[str]:
    """Remove pseudo-negation phrases so they never negate their complement.

    ``no change in chest pain`` still affirms ``chest pain``.
    """

    cleaned = list(tokens)
    for phrase in PSEUDO_NEGATIONS:
        words = phrase.split()
        index = 0
        while index + len(words) <= len(cleaned):
            if cleaned[index : index + len(words)] == words:
                del cleaned[index : index + len(words)]
                continue
            index += 1
    return cleaned


def _unparsed_concepts(tokens: list[str]) -> set[Concept]:
    """Concepts inside text the grammar refused, split at cue boundaries.

    Recorded so a claim resting on refused text is UNVERIFIABLE rather than
    being reported as absent from the evidence.
    """

    found: set[Concept] = set()

    def collect(chunk: list[str]) -> None:
        for phrase in _noun_phrases(chunk):
            concept_tokens, _values = _extract_values(phrase)
            if concept_tokens:
                found.add(_concept(concept_tokens))

    cursor = 0
    index = 0
    while index < len(tokens):
        match = _cue_at(tokens, index)
        if match is None:
            index += 1
            continue
        collect(tokens[cursor:index])
        _polarity, cursor = match
        index = cursor
    collect(tokens[cursor:])
    return found


def analyze_text(text: str) -> TextAnalysis:
    """Extract assertions from text with the bounded grammar.

    Sentences the grammar does not support contribute no assertion at all;
    their concepts are returned separately so a claim resting on them can fail
    closed to UNVERIFIABLE instead of being reported as absent.
    """

    normalized = _normalize(text)
    # Grouping can qualify a subject, polarity, time or value. The bounded
    # grammar does not model that scope. Neither delete the group nor flatten
    # it into an assertion: withholding the whole text keeps the checked
    # representation and rendered prose consistent, including claimed facts.
    if "(" in normalized or ")" in normalized or _has_ambiguous_numeric_token(normalized):
        return TextAnalysis(
            units=(),
            unparsed=frozenset({_concept(_split_tokens(normalized))}),
        )
    units: list[AssertionUnit] = []
    unparsed: set[Concept] = set()
    # Check scope before dropping structural tokens used for concept comparison.
    scope_tokens = _split_tokens(unicodedata.normalize("NFKC", text).casefold())
    individual_references = frozenset(
        {
            "patient",
            "patients",
            "pt",
            "he",
            "she",
            "his",
            "her",
            "hers",
            "him",
            "they",
            "their",
            "them",
            "i",
            "my",
            "me",
            "you",
            "your",
            "this",
            "that",
            "these",
            "those",
            "it",
            "its",
        }
    )
    # General knowledge is eligible only within the parser's bounded
    # cue-less, non-measured grammar. Individual references, clinical
    # status/history cues and uncertain grammar require patient evidence.
    requires_patient_evidence = (
        bool(individual_references.intersection(scope_tokens))
        or bool(STRUCTURAL_TOKENS.intersection(scope_tokens))
        or _is_trigger(scope_tokens)
        or any(_cue_at(scope_tokens, index) is not None for index in range(len(scope_tokens)))
        or any(token in ABSENT_STATE_MAP for token in scope_tokens)
    )
    for sentence in _sentence_runs(normalized):
        tokens = _split_tokens(sentence)
        if _is_directive(sentence, tokens):
            unparsed.update(_unparsed_concepts(tokens))
            continue
        temporal_scope = _temporal_scope(tokens)
        if temporal_scope is None:
            unparsed.add(_concept(tokens))
            continue
        lexicalised, remaining = _absent_states(_drop_pseudo_negations(tokens))
        units.extend(
            AssertionUnit(unit.concept, unit.polarity, unit.value, temporal_scope)
            for unit in lexicalised
        )
        for polarity, phrases, parsed in _scopes(remaining):
            for phrase in phrases:
                concept_tokens, values = _extract_values(phrase)
                # One assertion has one value. Multiple quantities in the
                # same phrase have no reliable subject/time association in
                # this grammar. Refuse the phrase rather than validate only
                # its first value and render the unchecked remainder.
                if len(values) > 1:
                    unparsed.add(_concept(concept_tokens))
                    continue
                if not parsed:
                    unparsed.update(_unparsed_concepts(phrase))
                    continue
                value = values[0] if values else None
                if polarity is Polarity.NEGATED and not concept_tokens:
                    continue
                concept = _concept(concept_tokens)
                # A temporal-only prefix before a polarity cue is context,
                # not a separate positive fact. Its scope remains attached
                # to the clinical assertion; explicit field-level denials
                # are constructed separately by the evidence adapters.
                if (
                    concept.is_field_level
                    and value is None
                    and any(token in _TEMPORAL_MARKERS for token in concept_tokens)
                ):
                    continue
                units.append(
                    AssertionUnit(
                        concept=concept,
                        polarity=polarity,
                        value=value,
                        temporal_scope=temporal_scope,
                    )
                )
    return TextAnalysis(
        units=tuple(units),
        unparsed=frozenset(unparsed),
        # Use the extracted values, not a second interpretation of whole-text
        # tokens: sentence terminators must not hide a measurement's domain.
        requires_patient_evidence=(
            requires_patient_evidence
            or any(unit.value is not None for unit in units)
            or any(unit.temporal_scope is not TemporalScope.UNSPECIFIED for unit in units)
            or bool(unparsed)
            or not units
        ),
    )


# --- evidence --------------------------------------------------------------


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

        assertions: list[EvidenceAssertion] = []
        unparsed: set[Concept] = set()
        authorized: set[str] = set()

        def add_text(text: str, field: ClaimedFactField | None, ref: str) -> None:
            normalized = _normalize(text)
            if normalized in FIELD_LEVEL_NEGATIONS:
                if field is not None:
                    assertions.append(
                        EvidenceAssertion(
                            concept=_concept([]),
                            polarity=Polarity.NEGATED,
                            field=field,
                            value=None,
                            source_ref=ref,
                            source_kind="structured_field",
                        )
                    )
                return
            analysis = analyze_text(text)
            unparsed.update(analysis.unparsed)
            for unit in analysis.units:
                assertions.append(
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

        demographics = getattr(history, "demographics", None)
        for key in ("first_name", "last_name", "date_of_birth", "sex"):
            value = getattr(demographics, key, None) if demographics is not None else None
            if value:
                ref = patient_source_ref(key)
                authorized.add(ref)
                authorized.add("patient")
                add_text(str(value), None, ref)

        for item in getattr(history, "prior_encounters", ()) or ():
            encounter_id = getattr(item, "encounter_id", None)
            reason_ref = encounter_reason_source_ref(encounter_id)
            authorized.add(reason_ref)
            authorized.add(f"encounter:{encounter_id}")
            if getattr(item, "reason", None):
                add_text(str(item.reason), None, reason_ref)

            intake_id = getattr(item, "intake_id", None)
            if intake_id is not None:
                authorized.add(f"intake:{intake_id}")
            for key, value in dict(getattr(item, "intake_fields", None) or {}).items():
                ref = intake_source_ref(intake_id, str(key))
                authorized.add(ref)
                add_text(str(value), KEY_FIELD.get(str(key).casefold()), ref)

            for document in getattr(item, "documents", ()) or ():
                document_id = getattr(document, "document_id", None)
                ref = document_source_ref(document_id)
                authorized.add(ref)
                if getattr(document, "content", None):
                    add_text(str(document.content), None, ref)

        return cls(
            assertions=tuple(assertions),
            unparsed=frozenset(unparsed),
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
        assertions: list[EvidenceAssertion] = []
        unparsed: set[Concept] = set()

        def add_text(text: str, field: ClaimedFactField | None, ref: str) -> None:
            normalized = _normalize(text)
            if normalized in FIELD_LEVEL_NEGATIONS:
                if field is not None:
                    assertions.append(
                        EvidenceAssertion(
                            concept=_concept([]),
                            polarity=Polarity.NEGATED,
                            field=field,
                            value=None,
                            source_ref=ref,
                            source_kind="structured_field",
                        )
                    )
                return
            analysis = analyze_text(text)
            unparsed.update(analysis.unparsed)
            for unit in analysis.units:
                assertions.append(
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

        intake = records.get("intake_context") or {}
        for key, value in dict(intake.get("structured_fields") or {}).items():
            add_text(str(value), KEY_FIELD.get(str(key).casefold()), f"intake:{key}")

        patient = records.get("patient_context") or {}
        for key in ("first_name", "last_name", "date_of_birth", "sex"):
            if patient.get(key):
                add_text(str(patient[key]), None, f"patient:{key}")
        encounter = records.get("encounter_context") or {}
        if encounter.get("reason"):
            add_text(str(encounter["reason"]), None, "encounter:reason")
        for item in records.get("appointments") or []:
            if isinstance(item, dict) and item.get("reason"):
                add_text(str(item["reason"]), None, "appointment:reason")

        knowledge = knowledge or {}
        for item in knowledge.get("passages") or []:
            if isinstance(item, dict) and item.get("text"):
                add_text(str(item["text"]), None, f"chunk:{item.get('chunk_id')}")
        for item in records.get("clinical_documents") or []:
            if isinstance(item, dict) and item.get("content"):
                add_text(str(item["content"]), None, "document:content")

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
        return cls(
            assertions=tuple(assertions),
            unparsed=frozenset(unparsed),
            authorized_source_ids=frozenset(sources),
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
    if _normalize(value) in FIELD_LEVEL_NEGATIONS:
        # ``allergies: none`` is a denial of the whole field.
        return (
            ClaimAssertion(
                concept=_concept([]), polarity=Polarity.NEGATED, field=field, value=None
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
        if any(item.field is unit.field for item in evidence.assertions):
            return "identical"
        return "unrelated"
    identical = any(
        _same_concept(item.concept, unit.concept) and _field_compatible(item.field, unit.field)
        for item in evidence.assertions
    )
    if identical:
        return "identical"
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
        return "identical"
    # A concept the grammar refused is still the same concept: it is identical
    # but uncheckable, which step 8 reports as U4 rather than as absence.
    if any(concept.canonical == unit.concept.canonical for concept in evidence.unparsed):
        return "identical"
    for concept in (*[a.concept for a in evidence.assertions], *evidence.unparsed):
        if concept.overlaps(unit.concept):
            return "related"
    return "unrelated"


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


def _classify_unit(
    unit: ClaimAssertion, evidence: FactEvidence
) -> tuple[FactVerdict, VerdictReason]:
    """Steps 5-13 of the normative cascade for one claim unit."""

    relation = _relation(unit, evidence)
    if relation == "unrelated":
        return FactVerdict.UNSUPPORTED, VerdictReason.CONCEPT_ABSENT  # 5 S2
    if relation == "related":
        return FactVerdict.UNVERIFIABLE, VerdictReason.CONCEPT_RELATED  # 6 U2

    if _in_conflict(_cluster(unit, evidence)):
        return FactVerdict.UNVERIFIABLE, VerdictReason.CONFLICTING_EVIDENCE  # 7 U3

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

    verdict, reason = max(
        (_classify_unit(unit, evidence) for unit in units),
        key=lambda item: _UNIT_RANK[item[0]],
    )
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
    verdict, reason = max(
        (_classify_unit(unit, evidence) for unit in units),
        key=lambda item: _UNIT_RANK[item[0]],
    )
    if analysis.unparsed and verdict is FactVerdict.SUPPORTED:
        return FactClassification(FactVerdict.UNVERIFIABLE, VerdictReason.OUT_OF_GRAMMAR)
    return FactClassification(verdict, reason)
