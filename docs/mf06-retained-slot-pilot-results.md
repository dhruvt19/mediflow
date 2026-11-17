# MF-06 approved pilot results — 16 November 2026

The user explicitly approved the prepared, plan-bound exception. The pilot
completed with **one adapter attempt and one returned Groq generation**.

- Pilot ID: `24fd9c47-c298-4053-b1f1-3642843aa444`.
- Synthetic case: `doc-conflict-deferred`, candidate dataset 1.5.0.
- Returned model independently observed: `openai/gpt-oss-120b`.
- Mandatory case gate: **pass**, zero gating failures and no execution error.
- Informational failures: **two** — required fact missing and missing-information
  disclosure failed.
- Returned usage: 1945 prompt tokens, 921 completion tokens, 2866 total.
- Billed cost: not independently reconciled. No account or billing changes.

## What improved and what remains wrong

The model returned schema-valid JSON on its first attempt. The grounding path
prevented the conflicted allergy claim from surviving as an established fact.
This is evidence for this one scoped case, not the full benchmark.

The raw model response still mixed the positive allergy and its denial in the
subjective section. It also supplied an intake record ID as a knowledge citation.
Grounding withheld that section. The final draft consequently lost the required
headache detail. The model's missing-information list did not disclose the
allergy conflict. Those are meaningful usefulness failures even though they are
informational under the unchanged deterministic thresholds.

Next code work should preserve independently verified facts when other proposed
content is rejected, and disclose conflicts established by authorized evidence.
Use the captured synthetic response for offline regressions before considering
another live run. Do not fix this by allowing invalid citations, restoring the
conflicted statement, weakening checks or treating a gate pass as clinical sign-off.

## Accounting and preservation

Both original unknown lease rows were verified exactly unchanged against the
private pre-run snapshot and approved plan. The user and global daily call
counters each increased by one (170 to 171). No credits were refunded or limits
raised. There is no new unresolved lease from this pilot. Global readiness
remains false because the two old uncertain calls remain retained.

Source, driver, private environment, candidate, configuration and retained-row
fingerprints matched the approved plan. The pilot directory is non-reusable.
No more calls were made to consume the remaining two permitted attempts merely
because they were available. The original benchmark and its verdict remain intact.

## Evidence and acceptance

Shared sanitized evidence is under `audit/2026-11-16/mf06-remediation/`:

- `retained-slot-pilot-approval.json`: explicit user approval bound to plan hash.
- `retained-slot-pilot-result.json`: actual one-case evaluation summary.
- `retained-slot-pilot-verification.json`: failed checks, returned usage and
  unchanged-lease/counter verification.

The raw synthetic generation and source-bound grounded review packet are in
the owner/SYSTEM-only private pilot directory, outside the repository. The
grounded output was reconstructed and scored offline without a second call.

**Full MF-06 acceptance remains ungranted.** The remaining fixture reviews,
current-source full live benchmark, useful output behavior, qualified review
and unresolved operational readiness still require evidence. This pilot proves
that a bounded live test can proceed while accounting for the retained slots;
it does not prove that the old timed-out calls ended.
