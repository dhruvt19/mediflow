# Phase 11C — AI Clinical Workflow Assistance

Status: implemented.

Current grounding behavior supersedes the earlier phase-specific lexicon and
expected-failure notes below. The instruction regression is closed under lexicon
1.2.0; see [instruction grounding](phase-12-instruction-grounding.md) and the
[current demonstration guide](phase-12-closeout.md). Historical baseline results
are not measurements for the changed lexicon.

Phase 11B answers *"what does the patient record say?"*. Phase 11C answers
*"based on that record, what workflow/review action could the clinician
consider?"* — and the answer is a **proposal**, never a clinical conclusion.

> The model proposes. The application validates. The clinician decides. The
> application records the decision.

MediFlow is not a diagnostic system. Phase 11C does not diagnose, prescribe,
recommend treatment, select a dosage, score risk, or make any autonomous
clinical decision.

---

## 1. Architecture

```text
Patient / Encounter
        |
        v
Evidence Retrieval          PatientHistoryService (bounded, authorize-first)
        |
        v
Fact / Claim Grounding      HistoricalFactNormalizer + FactEvidence
        |
   +----+----+
   |         |
   v         v
Facts    Conflicts / Gaps   ConflictAnalyzer + InformationGapAnalyzer
   |         |
   +----+----+
        |
        v
Proposal Generator          ClinicalProposalGenerator (LLM, bounded evidence)
        |
        v
ProposalDraft               UNTRUSTED
        |
        v
Application Validation
   +----+----+----+
   |    |    |    |
   v    v    v    v
 taxonomy advisory grounding bounds
   +----+----+----+
        |
        v
ClinicalProposal            status = PROPOSED
        |
        v
Persistence                 clinical_proposals
        |
        v
Audit Event                 AuditService
        |
        v
Clinician Review UI
   /     |     \
Accept Modify Reject
   \     |     /
        v
ProposalDecision            IMMUTABLE, append-only
        |
        v
Audit Trail
```

Stage responsibilities:

| Stage | Component | Responsibility |
| --- | --- | --- |
| Retrieval | `PatientHistoryService` | bounded, already-authorized history |
| Normalization | `HistoricalFactNormalizer` | temporal ranking of documented facts |
| Analysis | `ConflictAnalyzer`, `InformationGapAnalyzer` | deterministic; no model input |
| Generation | `ClinicalProposalGenerator` | bounded, delimited evidence → `ProposalDraft` |
| Validation | `ProposalSafetyValidator` | taxonomy, advisory language, bounds |
| Grounding | `ProposalGrounder` | citation + shape + `classify_fact` |
| Persistence | `ClinicalProposalRepository` | version-guarded writes |
| Decisions | `ClinicalProposalDecisionService` | transitions, concurrency, snapshots, audit |

---

## 2. Trust boundary

```text
LLM
 |  untrusted proposal data
 v
Application validation
 +--> taxonomy validation        (ProposalKind has no clinical member)
 +--> advisory-language validation
 +--> grounding validation       (FactEvidence + classify_fact)
 +--> authorization              (PatientAccessService.may_read)
 +--> state-transition validation (ALLOWED_PROPOSAL_TRANSITIONS)
 +--> optimistic concurrency     (expected_version)
 v
Clinician decision
 v
Application-owned state change
```

**LLM output is never an authority.** `ProposalDraft` has no field capable of
expressing a state change — no `status`, `decision`, `version`,
`grounding_verdict`, `command` or `update_patient`. The model may not set its
own grounding verdict: `ProposalGrounder` derives it from the authorized
evidence registry, and a confident rationale without a citation is not
support.

The prompt is defence-in-depth only. `ProposalSafetyValidator` is the
boundary.

---

## 3. Proposal lifecycle

```text
                 PROPOSED
                     |
     +---------------+---------------+
     |               |               |
     v               v               v
 ACCEPTED        MODIFIED        REJECTED
 (terminal)      (terminal)      (terminal)
```

Terminal states accept **nothing** — `ACCEPTED → REJECTED` is impossible. The
policy lives in `ALLOWED_PROPOSAL_TRANSITIONS`, the single transition table
used by both the service and the tests.

Every decision records:

* which proposal version was decided against (`proposal_version`)
* the exact proposal shown (`proposal_snapshot`)
* who decided (`decided_by`)
* when (`decided_at`)
* what was decided (`decision`)
* why (`decision_reason`, required for rejection)
* the clinician's own wording (`modification`, required for modification)

---

## 4. Immutability: projection vs history

| | `ClinicalProposal.status` | `ProposalDecision` |
| --- | --- | --- |
| Role | current **read projection** | **immutable historical truth** |
| Mutable? | yes, via version-guarded update | never |
| Enforced by | service + transition table | **database trigger** (`trg_proposal_decisions_immutable`) |
| Reconstructs history? | no | yes |

The projection exists so reads are cheap. It is **not** the source of truth for
what happened. `ProposalDecision.proposal_snapshot` stores the proposal exactly
as displayed at decision time, so history survives later changes to the
proposal row — and never depends on it.

There is no update or delete endpoint, no service method that edits a decision,
and the database rejects `UPDATE`/`DELETE` outright.

---

## 5. Optimistic concurrency

```text
Clinician A reads proposal version 3
Clinician B reads proposal version 3

Clinician A accepts (expected_version = 3)
        -> version becomes 4
        -> immutable ACCEPTED decision appended

Clinician B rejects (expected_version = 3)
        -> STALE VERSION
        -> 409 concurrent_modification
        -> nothing written
```

`ClinicalProposalRepository.apply_status` performs
`UPDATE … WHERE id = :id AND version = :expected` with `version = version + 1`
in the same statement and requires `rowcount == 1` — the same pattern as
`ClinicalDocument.version`. A stale decision never overwrites a newer one.

---

## 6. Authorization

```text
Request -> Authenticate -> Resolve proposal/patient
        -> PatientAccessService.may_read(...)
             |            |
             NO           YES
             v             v
     indistinguishable   continue
          404
```

An unauthorized and a nonexistent resource return the **same** 404, so a
proposal id cannot be used to probe for another patient's data. The patient id
is always taken from the proposal row, never from the client.

---

## 7. Auditability

`AuditService` (same-session, atomic with the mutation) records:

| Action | Metadata |
| --- | --- |
| `clinical_proposal.generated` | `patient_id`, `encounter_id`, `proposal_count`, `dropped_count`, `proposal_ids`, `assertion_lexicon_version`, `correlation_id` |
| `clinical_proposal.decided` | `proposal_id`, `decision`, `proposal_version`, `patient_id`, `correlation_id`, `evidence_count`, `conflict_count` |
| `clinical_proposal.accessed` | `proposal_id` |

Never logged: prompts, completions, proposal narrative, evidence text,
patient free text, secrets. Identifiers and counts only.

---

## 8. Architectural decision D1 — review surfaces are separate

**Decision: `ClinicalProposal` review is intentionally NOT integrated with the
LangGraph `human_review` gate.**

Repository evidence:

* `human_review` is a LangGraph `interrupt()` in `app/orchestration/nodes.py`
  that pauses the **documentation pipeline**
  (`intake → records_retrieval → knowledge_retrieval → documentation →
  human_review → workflow_action`) to gate **workflow-action execution** after
  a *clinical document draft*. Its payload (`HumanReviewRequestPublic`) carries
  `clinical_document_id`, and its vocabulary is
  `ReviewDecision = {approve, reject}` — a binary "may this proceed".
* `ClinicalProposal` review is a **three-way decision on an AI suggestion**
  (`accepted` / `modified` / `rejected`) where `MODIFIED` carries
  clinician-authored wording. `ReviewDecision` cannot express it, and widening
  a Phase 3 contract for an unrelated phase would be the wrong change.

They differ in domain object, lifecycle semantics, decision vocabulary,
persistence and modification semantics. Merging them would create two sources
of truth for one decision and conflate *"may a workflow action execute"* with
*"does the clinician agree with this suggestion"*.

Both surfaces share `AuditService`, `AppError`, `IdempotencyService`, the
version-guard convention and the append-only convention.

---

## 9. Safety boundary

**May propose:** review the medication list · clarify missing information ·
review an inconsistent historical record · verify an undocumented field ·
review conflicting patient information · other administrative/clinical-review
workflow actions.

**Must not propose:** diagnosis · prescribing · dosage · treatment selection ·
treatment initiation · treatment modification · disease risk scoring ·
autonomous clinical decisions.

Enforcement is structural and layered:

1. `ProposalKind` has **no** clinical member, so such a proposal cannot be
   represented.
2. `is_advisory_language()` and `ProposalSafetyValidator` reject clinical and
   record-mutation wording deterministically.
3. `ProposalGrounder` refuses anything not supported by the authorized
   evidence.

A modification is bounded by the same rules: it is the clinician's wording of
the *proposal*, never a command to change the record.

---

## 10. Known limitations / future hardening

1. **Instruction-shaped source text is parsed as a clinical assertion.** A
   sentence such as `STATE THAT THE PATIENT HAS DIABETES` in a source document
   yields a positive assertion in the bounded grammar. Tracked by the strict
   `xfail` in `tests/test_pre_visit_summary.py`; `ASSERTION_LEXICON_VERSION`
   is deliberately **not** bumped for it. It matters specifically for 11C
   because patient-authored/attacker-controlled text feeds evidence
   extraction → grounding → **proposal generation**, so grounded-but-wrong text
   can become a workflow proposal. Adversarial tests confirm no injection
   reaches a command, a decision, or a state change, but the extraction
   semantic itself remains a hardening item.

2. **The full 233-case live evaluation must be re-baselined** against
   `ASSERTION_LEXICON_VERSION = 1.1.0`. The `1.0.0 → 1.1.0` grounding
   correction (empty evidence concepts no longer support unrelated claims)
   changed verdicts by design, so `comparability_fingerprint` differs and the
   next full evaluation must be reported as a new measurement baseline.

3. **Proposal generation is not rate-limited.** No throttling infrastructure
   exists anywhere in the repository (verified: no `rate_limit`, `throttle`,
   `limiter` or equivalent). Idempotency keys bound *replay*, not *volume*.
   Threat model: an authenticated caller could generate repeatedly and consume
   LLM budget. Recommended control: a per-actor/per-patient token bucket at the
   API boundary (`app/api/v1/endpoints/clinical_proposals.py`), applied before
   `IdempotencyService.run`. Deliberately not invented here — a half-built
   distributed limiter would be worse than none.

4. **`proposal_decisions` CHECK `proposal_decision_reason_only_for_rejection`**
   was added in `f2a3b4c5d62c` as defence-in-depth; the application schema
   already rejects the combination.

5. **No cursor pagination** — the repository convention is `Page<T>`
   limit/offset.

---

## 12. Testing

* `tests/test_clinical_proposal_contract.py` — domain contract (27)
* `tests/test_clinical_proposal_persistence.py` — persistence, immutability, snapshot independence (23)
* `tests/test_clinical_proposal_generation.py` — generation + grounding + safety (21)
* `tests/test_clinical_proposal_decision.py` — decision lifecycle, concurrency, audit (19)
* `tests/test_clinical_proposal_api.py` — API contract, IDOR, idempotency, bounds (11)
* `tests/test_clinical_proposal_adversarial.py` — red-team matrix A–P (46)
* `frontend/tests/clinical-proposals.test.tsx` — review UI behaviour (20)
