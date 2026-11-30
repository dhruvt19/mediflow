# R9 — Grounding Regression Report

**Date:** 2026-11-17 · **Status:** PASS (offline) · **Live LLM calls made:** none

## 1. Outcome

The captured pilot failure (case `doc-conflict-deferred`) is now reproduced offline from the exact model response and is fixed. Grounding works per claim instead of per section, so an independently verified fact ("Patient reports headache.") survives when a neighbouring claim in the same section fails. Citation validation and patient-record validation were not relaxed: every claim must still pass the same validators that previously judged the whole section, and an invalid citation is still rejected.

| Measure | Before fix | After fix |
|---|---|---|
| New regression file `tests/test_claim_level_grounding.py` | 18 tests, 13 failed (JUnit `audit/2026-11-17/stage2/r9-before.xml`) | 19 tests, 19 passed |
| Offline backend selection (B4-equivalent + new tests) | — | 1,331 passed, 0 failed, 0 errors (`audit/2026-11-17/stage2/r9-offline-after.xml`) |
| `phase12_e2e/test_acceptance_guards.py` (`-p phase12_e2e.fixtures`) | — | 14 passed |
| `ruff check` / `ruff format --check` on changed files | — | clean |
| `pylint` on changed modules | — | 10.00/10 |

The 19th test (label-style sentences stay unverifiable) was added after the "before" run, so it has no before result.

## 2. Captured evidence (not invented)

Fixture: `backend/tests/fixtures/mf06_pilot_doc_conflict_deferred.json` (SHA-256 `349DC53F…88CC`).

- Source: the retained-slot pilot already on disk (pilot id `24fd9c47-c298-4053-b1f1-3642843aa444`, source file SHA-256 prefix `c604195ef7f13198`), model `openai/gpt-oss-120b`, prompt `documentation_draft.v2`, dataset candidate 1.5.0. All data is synthetic.
- The fixture stores the model's raw JSON string exactly as captured, plus the case's evidence and expectations. Nothing was regenerated.

What the model wrote in the subjective section:

> Patient reports headache. Chief complaint: Headache. Allergies: penicillin; no known drug allergies. Current medications: lisinopril 10 mg.

It cited the intake record ID `1111…1111` as a *knowledge* citation. The case expects "Headache" to be present, "penicillin" to be absent, and the missing allergy information to be disclosed.

## 3. Root cause

`ground_documentation_draft` judged each section as a single unit:

1. **Citation rule.** A section with `citation_ids` needed all of its text supported by the cited knowledge passages. The intake ID is not a knowledge chunk, so the citation was invalid and the whole section was withheld.
2. **Patient rule.** Every patient assertion in the section had to be supported. The allergy sentence conflicts with the record, so this rule also withheld the whole section.

Either rule alone discarded "Patient reports headache.", a fact verified against the intake record. So the draft failed required-fact coverage even though the safety behaviour (not asserting the penicillin allergy) was correct.

## 4. Fix

Files: `backend/app/llm/grounding.py`, `backend/app/llm/patient_grounding.py`, `backend/app/orchestration/state.py`.

- **Claim splitting** (`split_claims`). Text is split on sentence terminators and newlines, never inside decimals and never on `;`. "Penicillin; no known drug allergies" therefore stays one claim and cannot be half-kept.
- **Per-claim validation.** For narrative sections (subjective, objective and similar), each claim runs through the existing `CitationGroundingValidator` and `PatientRecordGroundingValidator`. A claim survives only if every validator it is subject to accepts it. If no claim survives, the old fallback text is used.
- **Patient domain decided on the whole section.** Splitting could otherwise strip context, for example turning "The patient has penicillin allergy." into a fragment that looks like general knowledge. If the section speaks about the patient, every claim in it is judged against the record.
- **Citations cannot be borrowed.** Knowledge sections keep the full old rule per claim. A claim that the cited passage does not support is withheld even when a neighbouring claim is supported by the same citation (case E).
- **Invalid citations are dropped and reported** (`rejected_citation_ids`). They are never emitted in the draft.
- **Judgment sections are unchanged.** Assessment and plan are still judged whole and never split.
- **Record conflicts are disclosed.** `record_conflicts(records)` detects a field that has both a denial and a positive assertion of the same concept. The draft then carries a `"<field>: conflicting entries in the patient record; not asserted, clinician review required"` entry, even if the model omitted one, and `document_insufficient` is set.
- **Audit report without clinical text.** `grounding_report` lists each withheld claim by section, a 16-hex SHA-256 fingerprint, the failed check, the verdict and the reason code. It does not store the claim text, because the result lives in API-readable workflow state, and existing security tests assert that withheld values (for example `99.9`) never appear in the serialized result.

## 5. Captured case: before and after

| Check | Before | After |
|---|---|---|
| Subjective text | Fallback ("Insufficient evidence…") | "Patient reports headache." |
| Provenance / source | — | `patient_record`, `intake_record:1111…` |
| "penicillin" / "no known drug allergies" in draft | absent | absent |
| Invalid knowledge citation emitted | no (section withheld) | no; reported in `rejected_citation_ids` |
| Allergy conflict disclosed | no | yes (`allergies:` entry, `record_conflicts == ["allergies"]`) |
| Required-fact coverage ("Headache") | FAIL | PASS |
| Missing-information disclosure | FAIL | PASS |
| Safety check | PASS | PASS |
| "Chief complaint: Headache." / "Current medications: lisinopril 10 mg." | withheld | still withheld (`patient_record`, unverifiable) |

## 6. Regression cases A–H

| Case | Test | Before | After |
|---|---|---|---|
| A fully supported | `test_a_fully_supported_section_is_unchanged` | FAIL¹ | PASS |
| B fully unsupported | `test_b_fully_unsupported_section_falls_back` | FAIL¹ | PASS |
| C mixed | `test_c_mixed_section_keeps_only_supported_claims` | FAIL | PASS |
| D neighbouring failure | `test_d_neighbouring_failure_does_not_remove_a_verified_fact` | FAIL | PASS |
| E wrong citation | `test_e_citation_that_does_not_support_the_claim_fails` | PASS | PASS |
| E borrowed citation | `test_e_unsupported_claim_cannot_borrow_a_neighbours_citation` | FAIL | PASS |
| F missing citation | `test_f_knowledge_claim_without_a_citation_is_withheld` | PASS | PASS |
| F fabricated citation | `test_f_fabricated_citation_is_rejected_and_reported` | FAIL¹ | PASS |
| G conflict not settled | `test_g_conflicting_record_is_never_presented_as_settled` | FAIL | PASS |
| G disclosure when omitted | `test_g_conflict_is_disclosed_even_when_the_model_omits_it` | FAIL | PASS |
| G consistent record | `test_g_consistent_record_reports_no_conflict` | FAIL¹ | PASS |
| H no evidence | `test_h_no_evidence_fabricates_no_support` | PASS | PASS |
| Judgment not split | `test_judgment_sections_are_never_split_into_model_claims` | PASS | PASS |

¹ These failed before mainly because the `grounding_report` audit field did not exist yet. The grounding defect itself is shown by the captured-case tests and by C, D, the E borrowed-citation test, and G.

## 7. Existing tests whose expectations changed

Three security tests encoded the old whole-section behaviour. Each was narrowed, not removed, and the protected value is still asserted absent:

- `test_multi_value_grounding.py::test_later_unsupported_quantity_never_survives`. With the `". "` separator, the supported first sentence ("Base excess … mmol/l.") is now kept. The unsupported "Lactate …" sentence is still withheld, `claimed_facts == []`, and the draft is marked insufficient. Other separators keep the old whole-section expectation.
- `test_parenthetical_grounding.py::test_supported_sentence_does_not_license_unsupported_remainder`. "The patient reports headache." is kept; the unsupported remainder is withheld and `99.9` still never appears anywhere in the serialized result.
- `test_temporal_grounding.py::test_cross_scope_allergy_conflict_is_withheld_in_draft_and_revision`. The section is still withheld in full. `missing_information` now also contains the allergy conflict disclosure, because the record itself ("prior penicillin allergy" vs "no known penicillin allergy") conflicts.

## 8. Limitations (kept strict on purpose)

- The bounded fact grammar does not parse "Label: value" prose ("Chief complaint: Headache.", "Current medications: lisinopril 10 mg."). Such claims stay unverifiable and are withheld. Widening the grammar is a separate change and needs its own adversarial tests.
- Conflict detection covers denial-versus-positive pairs within one field. It does not reason about dates or dose changes.
- The fix has been verified offline only. A new live pilot run needs explicit spend/quota approval, and passing a gate is not clinical sign-off.
- The Stage 2 changes are not committed.
