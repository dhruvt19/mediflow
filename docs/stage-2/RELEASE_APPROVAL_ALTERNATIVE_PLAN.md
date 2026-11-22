# Release approval alternative — owner decision required

Status: PREPARED; original native-reviewer requirement remains active until explicitly amended.

GitHub rejected the attempted `release-verification` required-reviewer rule with HTTP 422: "Failed to create the environment protection rule. Please ensure the billing plan supports the required reviewers protection rule." No passing reviewer rule is claimed. Official feature availability: https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments.

## Proposed private-repository control

Retain the private repository, strict required PR checks, sole-owner CODEOWNERS and original evaluation thresholds. Do not change billing, repository visibility or the engineering-only vulnerability decision.

Replace only the unavailable native environment-reviewer rule with a signed, single-use sole-owner release authorization. The receipt must identify the exact 40-character source commit, successful seven-job CI run, approved test-account/key fingerprint, synthetic dataset/configuration fingerprints, supported model, expiry, unique nonce and the unchanged 72-attempt/two-million-token/USD-1/30-minute ceilings. Keep its signing key private locally and verify against the reviewed public key. Retain the actual owner approval separately; generating a signature is not itself evidence of human approval.

The collector must be a manually dispatched, reviewed workflow in this same repository, initiated by the actual sole owner (`dhruvt19`), with no PR/fork trigger. Use an environment restricted to the approved protected source where the plan supports branch restrictions. Resolve and verify the exact successful ordinary CI run and collector source before admitting provider requests. Reject missing/expired/tampered approval, changed source/account/model/data/budget, replayed nonce, any uncertain previous collection or missing accounting state. Preserve normal provider admission and durable cumulative request/token/cost accounting. Never initialize another quota namespace around the blocked developer key.

The collector must actually execute the real provider, authenticated real-model retrieval, owned database checks, model/safety regression and complete-response performance smoke. The validator must retain the five actual PASS reports, source/run/actor identity and artifact hashes, and additionally validate the signed approval and single-use accounting. Failed, skipped, absent, altered or incomplete reports still block. Do not substitute the signature or manual dispatch for execution evidence.

## Original-baseline comparison

Original: an actual configured GitHub environment required-reviewer rule, checked through GitHub's API. This is unavailable under the observed plan and remains unfulfilled under the original contract.

Proposed: an explicitly owner-approved amendment with exact-source signed approval, authenticated manual workflow identity, single-use accounting and the same evidence gates. It is a different approval mechanism, not a claim that GitHub enabled the original feature. Reports must say which approved contract was satisfied.

No collector activation, signed approval representing the owner, requirement amendment, billing upgrade, visibility change, merge, deployment, clinical use or production approval is performed by this prepared plan. Implementation/verification of the alternative follows only after the owner selects it; the original comparison must remain visible.
