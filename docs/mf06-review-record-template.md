# MF-06 reviewer record — incomplete template

This template is not a completed review or acceptance decision. A qualified
clinician/mentor must review the actual generated documents and their source
evidence. Passing tests or a benchmark summary cannot substitute for that review.

## Identity and scope

- Reviewer name and role/qualification: **not supplied**.
- Review date: **not supplied**.
- Provider/model: Groq / `openai/gpt-oss-120b`.
- Reviewed run ID and source fingerprint: **not supplied**.
- Dataset version/hash and draft/revision prompt versions: **not supplied**.
- Generated-output archive and source-evidence location: **not supplied**.
- Decision: **pending**.

Current engineering code uses documentation draft/revision v2. A review of
another run or version does not establish acceptance of the current code.
The old failed run is `d05266fe-df0b-40da-88ad-9af4c556e1d0`; its runner did
not retain a full raw-output review archive.

## Criteria to agree before scoring usefulness

- Required clinical information and acceptable omissions: **not agreed**.
- Required citation behavior and source traceability: **not agreed**.
- Acceptable end-to-end latency, including retries: **not agreed**.
- Handling of incomplete records and contradictory sources: **not agreed**.
- Confirmed academic scope and human-review boundary: **not recorded**.

Keep the existing deterministic acceptance thresholds unchanged. Record all
failures and unresolved evidence rather than changing a criterion after seeing
the result to obtain a pass.

## Per-case review

Repeat this list for every required pilot/cohort case and each material failure:

- Case ID and generated artifact hash/location:
- Source evidence reviewed:
- Required facts preserved:
- Negation, uncertainty, units and temporal scope preserved:
- Unsupported, fabricated or contradictory assertions:
- Citations correctly support the cited statements:
- Missing information disclosed without inventing negative findings:
- Regeneration preserves supported information and follows safe feedback:
- Clinical usefulness assessment and reasons:
- Latency observation against the agreed criterion:
- Decision: pass / fail / cannot assess:
- Required correction and verification:

Inspect `audit/2026-11-16/mf06-remediation/contradiction-evidence-coverage.json`
when checking source adequacy. Its literal coverage flags are review aids,
not automatic clinical judgments or permission to drop difficult cases.

## Final decision

- Required review population fully covered: **unverified**.
- All material findings resolved with evidence: **unverified**.
- Current-source live deterministic gates passed: **unverified**.
- Provider readiness and operational evidence complete: **no**.
- Reviewer sign-off and date: **not supplied**.
- MF-06 acceptance: **not granted**.
