# Future scope and research plan

## Short term - academic project readiness

Reconcile historical README/release statements with source; freeze an exact demo commit and sanitized configuration; run guarded connected workflows on disposable storage; capture a synthetic end-to-end demonstration including denied access, no evidence, malformed output, rejected review and failed follow-up action. Add verified literature citations and institution-specific report material. Demonstrate all three manual document types while clearly labeling the current AI SOAP-draft path. Review keyboard navigation, focus/error presentation and responsive screens.

## Medium term - operational engineering

Validate the intended deployment's actual search authentication/network exposure, secret delivery and backup restoration. Run hosted CI on the reviewed release head. Implement and verify an organizational identity/MFA lifecycle if required; define token/session expiration consistently. Choose a multi-host admission design before scaling workers across hosts. Add centralized metrics/logs/traces and alert ownership; test independent recovery of PostgreSQL/checkpoints, search indexes and blob metadata. Add file content scanning and safe preview only through an explicit threat model and retention policy.

## Long term - research extensions

Evaluate retrieval no-match calibration, richer temporal/conflict grounding and clinically reviewed claim-level provenance. Compare hybrid/reranker ablations using versioned datasets and repeated runs. Study clinician correction time and unsupported-fact rates under blinded review. Multilingual interaction, voice transcription, OCR or multimodal record extraction would each require new ingestion, access, evaluation and consent controls; they are proposed extensions, not existing capabilities. No autonomous diagnosis or prescribing is implied by these ideas.

Prioritize changes using observed failure severity, affected user journey and reproducible evidence rather than arbitrary completion percentages. Safety-critical clinical adoption requires qualified external acceptance in addition to engineering completion.
