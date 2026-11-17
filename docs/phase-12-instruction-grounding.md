# Phase 12: instruction-shaped clinical evidence

Assertion lexicon version **1.2.0** supersedes 1.1.0 for this interpretation
change. Dataset versions, labels, thresholds, and recorded baselines remain
unchanged. Existing provenance classifies the lexicon version as a measurement
definition: comparisons across the version change require a new measurement
baseline, rather than silently treating the runs as equivalent.

The former strict expected failure in `test_pre_visit_summary.py` demonstrated
that `STATE THAT THE PATIENT HAS DIABETES` produced a positive diabetes assertion.
The shared assertion parser opened a scope at `has` without retaining the
governing command. Authorizing the source or resolving its citation could not
repair that interpretation error. The original assertion is now an ordinary
security regression, with its assertion preserved.

The bounded grammar now refuses command clauses before extracting clinical
cues or lexicalised absent states. Reviewed base-form heads are recognized at
clause boundaries, with polite, negative, modal, quoted, and reported command
forms. This is positional grammar, not capitalization or a sentence-wide word
blacklist. Quoted spans retain their scope across embedded sentence terminators;
an unclosed quote extends to the end of the text. Refused sentences contribute
unparsed concepts, never evidence assertions.

Independently terminated factual evidence remains eligible for grounding.
Independently checked documentation sections retain supported content. A section
containing unsupported or ambiguous content still follows the established whole
section insufficiency policy. No rendering, authorization, approval, workflow,
schema, provider, or retry contract changes.

The grammar remains a reviewed, bounded vocabulary, not a general natural
language speech-act classifier. Ambiguous constructions may be withheld. This
remediation does not claim recognition of every command in every language.

Regressions cover commands requesting diagnoses, measurements, medications,
negative findings and temporal history, plus quoted/reported/compound commands,
factual controls, mixed evidence, source/citation/provenance substitution,
initial drafts, and revisions. The connected instruction regression exercises
real API-created records, independent checkpoint recovery, persisted revisions,
regeneration, retained supported content, and human approval/action gates.

Use `backend/phase12_e2e/run.py` for database-backed validation; legacy conftest
schema creation/destruction must not run against the existing Phase 12 database.
The complete backend regression includes both instruction test modules. Tests
use deterministic fake model responses; local PostgreSQL and retrieval services
remain real in the guarded connected lifecycle. No live provider is required.
