# Stage 2 remaining-gate execution plan

Status: the sole owner reauthorized completion after the outstanding blockers and this bounded execution proposal were presented. Continue within the ceilings below; no unbounded spend is inferred. A usable designated provider-test account and authenticated SonarCloud access are still unavailable. Authorization does not create credentials or prove a passing result. This plan preserves the original Stage 2 requirements and acceptance thresholds.

## Guarded provider collection

Use the project's configured Groq `openai/gpt-oss-120b` adapter, the existing reviewed synthetic 18-case latency/evaluation cohort, the existing DocumentationAgent prompts and deterministic safety evaluators. Never substitute FakeLlmClient for a live result. No real patient data, uploads, clinical actions or production deployment are included.

Proposed hard ceiling for this completion attempt: 72 outbound generation attempts, 20,000 UTF-8 prompt bytes plus a conservative 512-token framing reservation per attempt, 4,096 output tokens per attempt, 2,000,000 total conservatively reserved tokens and USD 1 total reserved provider cost. Every retry consumes the same budget. Run sequentially, with a 90-second request timeout, a 30-minute overall collection deadline and no automatic second collection after exhaustion. Retain uncertain charges/reservations on cancellation or ambiguous provider outcomes. Exceeding a cap fails the gate before dispatch.

Groq's inspected model page lists USD 0.15/M input tokens and USD 0.60/M output tokens. The collector must revalidate the approved pricing/configuration before live execution and reserve conservatively before every request. A provider price or model change requires review. Sources: https://console.groq.com/docs/model/openai/gpt-oss-120b and https://console.groq.com/docs/your-data. Only repository-defined synthetic fixtures may be transmitted, under the owner's existing provider agreement; this plan does not change account data-retention settings or accept new terms on the owner's behalf.

Use the normal admission/quota controller. The existing three uncertain leases must remain intact unless actual provider-terminal evidence is supplied and separately reviewed. Do not raise limits, disable admission, change the HMAC identity, or create a different store around the existing developer key. If that account remains blocked, execution requires a separately designated test account/key and its explicit budget acceptance; keep the key in a private local configuration or protected CI environment, never chat or Git.

Implement an exact-head collector with real provider, RAG, database, model-regression and complete-response performance reports. Sanitize and validate artifacts before freezing hashes. Exercise missing prerequisites, budget exhaustion, timeouts, safety failures and corrupt evidence as negative cases. A collector reporting BLOCKED or FAIL is not a release PASS.

## Source-security review

Read the current SonarCloud annotations and affected source paths. Fix genuine trust-boundary defects and retain regression evidence. Do not blanket-exclude source, weaken the quality profile, suppress the existing failed check or rewrite immutable Stage 0 validation artifacts. Remaining issue-level decisions require authenticated SonarCloud access and actual supporting evidence.

## Legacy recovery

Preserve the original stopped source, the verified forensic archive, all original volumes and the configured 5545 application database. Investigate checkpoint/control/WAL metadata on a separately owned, unexposed forensic clone; begin with read-only tools and ordinary recovery only. No `pg_resetwal`, original-volume repair, source replacement, cutover, container deletion or acceptance of possible data loss is authorized by this plan. If non-destructive recovery cannot establish integrity, present the specific recovery/loss choice with evidence to the sole owner.

## Exit

Stage 2 becomes PASS only after the original required gates have actual passing evidence for the reviewed source. Provider-free CI success, an owner budget approval, or preservation of a corrupt source alone does not establish full completion. Merge and deployment remain separate actions.
