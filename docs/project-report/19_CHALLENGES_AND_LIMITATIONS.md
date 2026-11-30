# Challenges and limitations

## Integration and state consistency

The graph checkpoint, ORM business transaction and filesystem blob operation are different commit domains. Current code uses explicit orchestration, retries/reconciliation, local transactional locks and atomic blob visibility, but those mechanisms do not create a distributed transaction. Crash boundaries require real integration tests and recoverable operational procedures. Dual knowledge indexes introduce another consistency boundary during replacement and recovery.

## Model and retrieval reliability

Typed JSON removes structural ambiguity but cannot establish factual truth. Deterministic grounding depends on the coverage of field, lexical, temporal and assertion rules. A relevant-looking nonempty retrieval result is not calibrated evidence for every query. The code surfaces backend failure and no-evidence states, while clinical relevance, no-match behavior and performance across new language remain empirical questions. The configured default model is a string, not proof of accessible or approved service.

## Authorization and scope

Two roles are implemented, with both patient-level care and encounter-level assignment rules. Their distinction is important when documenting capabilities. Extended features exist beyond the original core scope, including billing; source existence and release acceptance are separate. Proposal acceptance must not be narrated as treatment execution, and workflow approval must not be narrated as automatic document finalization.

## Operations and security

Admission state is shared across workers on one host; multi-host enforcement needs a different design or an explicitly constrained deployment. Metrics are process-local and not durable cluster telemetry. Source definitions support containers and authenticated search, but current deployment state and hosted CI were not checked. Existing shared-service exposure described historically remains unverified today. Secret managers, centralized monitoring/alerting and production recovery objectives are not demonstrated.

## Testing and documentation drift

Large tests and audit reports provide depth but can mix historical phases. The README includes old statements that AI drafting is absent or RAG is unwired; current graph/service code contradicts those historical descriptions. Release documents contain superseded status language. Existing reports are useful context but must not override source or fresh results. The selected test run does not replace connected acceptance or a fresh browser walkthrough.

## User experience and clinical evaluation

The implementation contains staff-facing forms and safety signals, but no new accessibility audit, formal usability study, qualified clinical review or institutional acceptance was conducted. Files are opaque and MIME declarations are not content scanning. No real-patient data, attachments or private environment values were inspected. These deliberate evidence limits must remain visible in an academic evaluation.
