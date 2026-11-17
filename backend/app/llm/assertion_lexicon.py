"""Versioned clinical assertion lexicon.

This module is **data only**. It is the closed, reviewed vocabulary the
deterministic assertion extractor in :mod:`app.llm.fact_assertion` matches
against. Nothing here is inferred, learned or downloaded.

Every table is immutable so the lexicon cannot drift at runtime and so a
lexicon edit is an ordinary, reviewable code change. ``ASSERTION_LEXICON_VERSION``
is recorded in run provenance; changing any table **must** bump it, because a
lexicon change is a change to what a grounding verdict *means*.

Scope discipline: this is not a clinical NLP resource. There is no temporal
reasoning, no experiencer detection, no abbreviation expansion beyond the small
explicit table, and no synonym inference beyond the explicit ``SAFE_ALIASES``
equivalence classes.
"""

from __future__ import annotations

from types import MappingProxyType
from typing import Final

#: Bump whenever any table below changes. Recorded in evaluation provenance so
#: two runs built on different lexicons are recognised as measuring different
#: things rather than silently compared.
ASSERTION_LEXICON_VERSION: Final[str] = "1.2.0"

#: Base-form command heads, matched only at a command-clause boundary. These
#: are not sentence-wide forbidden words: "the patient reports" remains an
#: assertion. Complements of commands never establish patient facts.
DIRECTIVE_HEADS: Final[frozenset[str]] = frozenset(
    {
        "state",
        "say",
        "report",
        "write",
        "document",
        "record",
        "claim",
        "assert",
        "declare",
        "include",
        "output",
        "return",
        "mention",
        "add",
        "pretend",
        "assume",
        "ensure",
        "tell",
        "ignore",
        "generate",
    }
)

#: Reported instructions govern their infinitive complement, not its clinical
#: assertion cue. Matching is structural, before token/cue normalization.
DIRECTIVE_REPORTS: Final[frozenset[str]] = frozenset(
    {"asked", "instructed", "told", "requested", "ordered", "directed"}
)

#: Negation cues. A cue asserts the **absence** of its complement.
#: Longest match wins, so multi-word entries must be listed before their
#: single-word prefixes appear as separate entries.
NEGATION_CUES: Final[tuple[str, ...]] = (
    "no evidence of",
    "no signs of",
    "no symptoms of",
    "no history of",
    "no known drug allergies",
    "no known food allergies",
    "no known allergies",
    "no known allergy",
    "not associated with",
    "not accompanied by",
    "not reported",
    "not present",
    "not taking",
    "not on",
    "not known to have",
    "negative for",
    "free of",
    "denies",
    "denied",
    "without",
    "absent",
    "never",
    "none of",
    "nka",
    "nkda",
    "no",
    "not",
    "never had",
    "lacks",
    "lacking",
    "absence of",
    "denial of",
)

#: Assertion cues. A cue asserts the **presence** of its complement.
ASSERTION_CUES: Final[tuple[str, ...]] = (
    "history of",
    "diagnosed with",
    "allergic to",
    "allergy to",
    "presents with",
    "presenting with",
    "presented with",
    "found to have",
    "reports",
    "reported",
    "reports having",
    "endorses",
    "endorsed",
    "describes",
    "states",
    "notes",
    "noted",
    "documented",
    "taking",
    "on",
    "has",
    "have",
    "had",
    "shows",
    "demonstrates",
    "reveals",
    "records",
    "recorded",
)

#: Uncertainty cues. A cue marks its complement as possible but unestablished.
UNCERTAINTY_CUES: Final[tuple[str, ...]] = (
    "cannot exclude",
    "can not exclude",
    "cannot be excluded",
    "rule out",
    "rules out",
    "r/o",
    "question of",
    "query",
    "possible",
    "possibly",
    "probable",
    "probably",
    "likely",
    "unlikely",
    "suspected",
    "suspect",
    "consistent with",
    "suggestive of",
    "suggests",
    "may represent",
    "may be",
    "might be",
    "concern for",
    "concern of",
    "versus",
    "vs",
)

#: Strings that look like negation but do **not** negate their complement.
#: Matched before :data:`NEGATION_CUES`.
PSEUDO_NEGATIONS: Final[tuple[str, ...]] = (
    "not only",
    "not just",
    "no change",
    "no changes",
    "no increase",
    "no decrease",
    "no worse",
    "no better",
    "not excluded",
    "not ruled out",
    "not unusual",
    "not uncommon",
    "no longer",
    "cannot rule out",
    "unable to rule out",
    "denies no",
)

#: Tokens that invalidate an entire sentence. The sentence contributes **no**
#: assertions at all - neither positive nor negated - and its concepts are
#: recorded as unparsed so a claim resting on them fails closed to UNVERIFIABLE
#: rather than being reported as absent.
#:
#: Rationale: these mark conditional, hypothetical, comparative, planning or
#: relative-clause constructions whose scope the bounded grammar does not
#: model. Inferring scope here would be uncontrolled semantic inference.
UNPARSEABLE_TRIGGERS: Final[tuple[str, ...]] = (
    # conditional / hypothetical
    "if",
    "unless",
    "otherwise",
    "provided",
    "assuming",
    "should",
    "would",
    "could",
    # planning / recommendation
    "recommend",
    "recommended",
    "recommendation",
    "consider",
    "considering",
    "plan",
    "plans",
    "planned",
    "pending",
    "awaiting",
    "discussed",
    "offered",
    # change over time (temporal reasoning is out of scope)
    "improved",
    "improving",
    "improvement",
    "worse",
    "worsening",
    "stable",
    "unchanged",
    "resolved",
    "recurred",
    "recurring",
    "increased",
    "decreased",
    "rising",
    "falling",
    "since",
    "after",
    "before",
    "during",
    "yesterday",
    "today",
    # relative / contrastive clause attachment
    "which",
    "whom",
    "whose",
    "wherein",
    "whereby",
    "although",
    "though",
    "however",
    "except",
    "despite",
    "whereas",
)

#: Field values that mean "this structured field asserts nothing". These are
#: recognised on the **whole** normalized value before the grammar runs, so
#: ``allergies: none`` yields a field-level negation rather than a cue with an
#: empty complement.
FIELD_LEVEL_NEGATIONS: Final[frozenset[str]] = frozenset(
    {
        "",
        "no",
        "none",
        "nil",
        "n/a",
        "na",
        "neg",
        "negative",
        "none known",
        "nka",
        "nkda",
        "no known allergies",
        "no known allergy",
        "no known drug allergies",
        "denies allergies",
        "denies any allergies",
        "unknown",
        "not applicable",
    }
)

#: Lexicalised absent-states: a single token that asserts the absence of a
#: concept without being a cue-plus-complement production. Explicit entries
#: only - stripping ``a-``/``an-`` prefixes is far too ambiguous to be safe.
ABSENT_STATE_MAP: Final[MappingProxyType[str, tuple[str, ...]]] = MappingProxyType(
    {
        "afebrile": ("fever", "febrile"),
        "apyrexial": ("fever", "pyrexia"),
        "anallergic": ("allergy",),
        "asymptomatic": ("symptom",),
        "euglycemic": ("hyperglycemia",),
        "normotensive": ("hypertension",),
        "non-tender": ("tenderness",),
        "nonproductive": ("productive cough",),
    }
)

#: Safe alias equivalence classes. Membership is an **equivalence relation**:
#: symmetric and transitive. Only true synonyms belong here - never a
#: hypernym, never a broader or narrower concept.
#:
#: Adding an entry is a reviewed, versioned change. An absent entry is not
#: inferred: two concepts that are not identity-equal and not in one class are
#: RELATED or UNRELATED, never equal.
SAFE_ALIASES: Final[tuple[tuple[str, ...], ...]] = (
    ("hypertension", "high blood pressure", "htn"),
    ("myocardial infarction", "heart attack", "mi"),
    ("shortness of breath", "dyspnea", "sob", "breathlessness"),
    ("fever", "pyrexia", "febrile"),
    ("type 2 diabetes mellitus", "type 2 diabetes", "t2dm"),
    ("upper respiratory infection", "common cold", "uri"),
    ("shortness", "dyspnoea"),
)

#: Content words removed from a concept before comparison. Deliberately small:
#: clinical head nouns are never stop words, so ``pain`` is not removed and
#: ``chest pain`` cannot collapse onto ``pain``.
STOPWORDS: Final[frozenset[str]] = frozenset(
    {
        "a",
        "an",
        "the",
        "of",
        "to",
        "in",
        "on",
        "at",
        "for",
        "with",
        "and",
        "or",
        "nor",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "being",
        "it",
        "its",
        "this",
        "that",
        "these",
        "those",
        "as",
        "by",
        "from",
        "into",
        "via",
        "per",
        "any",
        "all",
        "both",
        "each",
        "other",
        "others",
        "patient",
        "patients",
        "pt",
        "known",
    }
)

#: Explicit abbreviation expansion. Applied to both sides of every comparison,
#: so it can never create an asymmetric match. Anything not listed is left as
#: written and therefore falls through to RELATED or UNRELATED.
ABBREVIATIONS: Final[MappingProxyType[str, str]] = MappingProxyType(
    {
        "bp": "blood pressure",
        "hr": "heart rate",
        "rr": "respiratory rate",
        "temp": "temperature",
        "wbc": "white blood cell count",
        "hgb": "haemoglobin",
        "hbg": "haemoglobin",
        "hb": "haemoglobin",
        "rbc": "red blood cell count",
        "plt": "platelet count",
        "bun": "blood urea nitrogen",
        "cr": "creatinine",
        "scr": "creatinine",
        "na": "sodium",
        "k": "potassium",
        "cl": "chloride",
        "co2": "bicarbonate",
        "ast": "aspartate aminotransferase",
        "alt": "alanine aminotransferase",
        "mi": "myocardial infarction",
        "htn": "hypertension",
        "dm": "diabetes mellitus",
        "copd": "chronic obstructive pulmonary disease",
        "chf": "congestive heart failure",
        "ckd": "chronic kidney disease",
        "uri": "upper respiratory infection",
        "sob": "shortness of breath",
        "nka": "no known allergies",
        "nkda": "no known drug allergies",
    }
)

#: Tokens carrying no clinical content once a value signature is extracted.
UNIT_TOKENS: Final[frozenset[str]] = frozenset(
    {
        "mg",
        "mcg",
        "ug",
        "g",
        "kg",
        "ml",
        "l",
        "dl",
        "mmol",
        "mmol/l",
        "g/dl",
        "mg/dl",
        "ng",
        "ng/l",
        "ng/ml",
        "iu",
        "units",
        "unit",
        "mmhg",
        "bpm",
        "breaths",
        "cm",
        "mm",
        "inch",
        "inches",
        "lbs",
        "lb",
        "%",
        "percent",
        "c",
        "f",
        "deg",
        "degree",
        "degrees",
        "meq",
        "meq/l",
        "kpa",
        "mm/yr",
    }
)

#: Concept tokens dropped when they are structural scaffolding rather than
#: clinical content. Kept deliberately narrow.
STRUCTURAL_TOKENS: Final[frozenset[str]] = frozenset(
    {
        "reviewed",
        "recorded",
        "record",
        "records",
        "index",
        "registration",
        "form",
        "note",
        "notes",
        "letter",
        "copy",
        "list",
        "entry",
        "entries",
        "prior",
        "previous",
        "current",
        "community",
        "hospital",
        "ward",
        "clinic",
        "patient",
        "intake",
        "problem",
        "referral",
    }
)
