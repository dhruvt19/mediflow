"""Normalization and the bounded assertion grammar.

:func:`analyze_text` turns text into polarity-bearing assertion units. The
grammar is deliberately bounded: text outside it yields **no** assertions, and
its concepts are reported as unparsed so a claim resting on it fails closed to
UNVERIFIABLE rather than being guessed at. See :mod:`app.llm.assertion_lexicon`
for the closed vocabulary and :mod:`app.llm.fact_assertion` for the pipeline.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping

from app.llm.assertion_lexicon import (
    ABBREVIATIONS,
    ABSENT_STATE_MAP,
    ASSERTION_CUES,
    DIRECTIVE_HEADS,
    DIRECTIVE_REPORTS,
    NEGATION_CUES,
    PSEUDO_NEGATIONS,
    SAFE_ALIASES,
    STOPWORDS,
    STRUCTURAL_TOKENS,
    UNCERTAINTY_CUES,
    UNIT_TOKENS,
    UNPARSEABLE_TRIGGERS,
)
from app.llm.assertion_model import (
    AssertionUnit,
    Concept,
    Polarity,
    TemporalScope,
    TextAnalysis,
    ValueSignature,
)

__all__ = ["analyze_text", "make_concept", "normalize_text", "split_tokens"]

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


def normalize_text(text: str) -> str:
    """Casefold and unify separators/spacing without deleting clinical text."""

    folded = unicodedata.normalize("NFKC", text).casefold()
    return " ".join(
        folded.replace("\u2013", "-").replace("\u2014", "-").replace("\u2212", "-").split()
    )


def split_tokens(text: str) -> list[str]:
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


def make_concept(tokens: list[str]) -> Concept:
    ordered = tuple(sorted(_content_tokens(tokens)))
    return Concept(tokens=ordered, canonical=_ALIAS_CANONICAL.get(ordered, ordered))


def _phrase_tokens(phrase: str) -> tuple[str, ...]:
    return tuple(sorted(_content_tokens(split_tokens(normalize_text(phrase)))))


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
        split_tokens(part) for part in re.split(r"""[:"'\u201c\u201d\u2018\u2019]""", sentence)[1:]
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
                AssertionUnit(concept=make_concept(split_tokens(phrase)), polarity=Polarity.NEGATED)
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
                found.add(make_concept(concept_tokens))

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

    normalized = normalize_text(text)
    # Grouping can qualify a subject, polarity, time or value. The bounded
    # grammar does not model that scope. Neither delete the group nor flatten
    # it into an assertion: withholding the whole text keeps the checked
    # representation and rendered prose consistent, including claimed facts.
    if "(" in normalized or ")" in normalized or _has_ambiguous_numeric_token(normalized):
        return TextAnalysis(
            units=(),
            unparsed=frozenset({make_concept(split_tokens(normalized))}),
        )
    units: list[AssertionUnit] = []
    unparsed: set[Concept] = set()
    # Check scope before dropping structural tokens used for concept comparison.
    scope_tokens = split_tokens(unicodedata.normalize("NFKC", text).casefold())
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
        tokens = split_tokens(sentence)
        if _is_directive(sentence, tokens):
            unparsed.update(_unparsed_concepts(tokens))
            continue
        temporal_scope = _temporal_scope(tokens)
        if temporal_scope is None:
            unparsed.add(make_concept(tokens))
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
                    unparsed.add(make_concept(concept_tokens))
                    continue
                if not parsed:
                    unparsed.update(_unparsed_concepts(phrase))
                    continue
                value = values[0] if values else None
                if polarity is Polarity.NEGATED and not concept_tokens:
                    continue
                concept = make_concept(concept_tokens)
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
