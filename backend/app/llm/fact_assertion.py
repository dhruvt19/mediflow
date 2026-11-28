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

Layout
------
This module is the public entry point; import from here. The implementation
lives in four cohesive modules:

* :mod:`app.llm.assertion_model` - immutable value objects and verdict enums;
* :mod:`app.llm.assertion_grammar` - normalization and the bounded grammar;
* :mod:`app.llm.assertion_evidence` - authorized evidence and source references;
* :mod:`app.llm.assertion_cascade` - claim analysis and the verdict cascade.
"""

from __future__ import annotations

from app.llm.assertion_cascade import analyze_claim, classify_fact, classify_text
from app.llm.assertion_evidence import (
    KEY_FIELD,
    FactEvidence,
    ParsedSourceRef,
    document_source_ref,
    encounter_reason_source_ref,
    intake_source_ref,
    parse_source_ref,
    patient_source_ref,
)
from app.llm.assertion_grammar import analyze_text
from app.llm.assertion_lexicon import ASSERTION_LEXICON_VERSION
from app.llm.assertion_model import (
    AssertionUnit,
    ClaimAssertion,
    Concept,
    EvidenceAssertion,
    FactAssertionError,
    FactClassification,
    FactVerdict,
    Polarity,
    TemporalScope,
    TextAnalysis,
    ValueSignature,
    VerdictReason,
)

__all__ = [
    "ASSERTION_LEXICON_VERSION",
    "KEY_FIELD",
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
    "VerdictReason",
    "analyze_claim",
    "analyze_text",
    "classify_fact",
    "classify_text",
    "document_source_ref",
    "encounter_reason_source_ref",
    "intake_source_ref",
    "parse_source_ref",
    "patient_source_ref",
]
