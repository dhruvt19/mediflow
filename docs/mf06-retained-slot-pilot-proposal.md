# Proposed MF-06 pilot with retained leases

Status: prepared and tested; **not approved or executed**.

Provider dashboards are unavailable to the user. Local history cannot prove
that either old timeout ended. Both lease records and their call credits must
therefore remain retained. No reconciliation or production readiness is claimed.

The existing MF-06 stop rule forbids new dispatch on an uncertain/expired lease.
This proposal needs explicit user approval as a narrow exception to that stop
rule. It does not change the standard client factory or readiness behavior.

## Exact proposed scope

- One synthetic case: `doc-conflict-deferred`, candidate dataset 1.5.0.
- Existing Groq endpoint and `openai/gpt-oss-120b` model.
- At most three adapter attempts in one non-reusable pilot directory.
- At most one new request at a time; existing user/global limits remain 3/4.
- Both unknown reservations occupy their existing slots throughout the pilot.
- Existing daily quotas, input limit (64000 bytes) and output limit (4096 tokens)
  remain active. Every new attempt uses the same real admission/accounting code.
- Dispatch window: 180 seconds; HTTP transport timeout: 45 seconds. Transport
  timeout is not a guaranteed total wall-clock deadline. Known token usage
  controls pacing; absent usage is unknown, not zero, and uses conservative
  spacing. Stop on rate limit, new timeout, changed source/environment or changed
  retained reservations; no automatic retry after those stop conditions.
- No account changes or upgrades. Billing tier is not independently verified;
  the previous free-tier-only authorization does not establish measured cost.
- Synthetic outputs are archived privately under the existing owner/SYSTEM-only
  output directory for diagnosis and later qualified review.

The frozen plan includes source, driver, private environment, candidate dataset,
configuration and retained-row fingerprints. Execution requires a separate
approval receipt bound to the exact plan SHA-256. No receipt has been created.
An existing attempted pilot directory cannot be resumed or overwritten.

## Verification

`reviewed_pilot.py` and `test_reviewed_pilot.py` are in
`audit/2026-11-16/mf06-remediation/`. Fifteen offline guard tests passed. Ruff
lint and formatting passed. Actual preparation dispatched nothing. An attempted
execution without the approval receipt refused before constructing a provider
client. The private output root ACL permits only the owner and SYSTEM.

These fifteen tests are separate from the 853 application/evidence checks; they
do not establish a live result. No pilot calls, lease releases, quota refunds,
storage changes or paid upgrades were made while preparing this proposal.

## Outcomes and limits

Any result covers one pilot case only. It cannot stand in for the complete
benchmark or qualified clinical/mentor review. It cannot turn uncertain provider
history into a known terminal outcome. Global readiness remains false while the
two old uncertain leases exist. Full MF-06 acceptance remains ungranted.

To execute after explicit approval, create the plan-bound approval receipt and
run the saved driver with `--execute`. Do not manufacture provider confirmation,
call the reconciliation CLI, delete the retained rows, raise limits or restart
the old completed benchmark to make this pilot run.
