# Performance and AI evaluation

## Implemented evaluation methodology

The evaluation subsystem separates dataset validation, case routing, evaluators, aggregation, metric contracts, safety gates, baselines, provenance compatibility and report publication. Versioned datasets live under `backend/data/evaluation/datasets/`; corresponding baselines and known-failure records exist under their own directories. Corpus fixtures are synthetic; case counts and labels are not a clinical trial sample.

Retrieval precision@K is the relevant retrieved count divided by the evaluated top-K result denominator under the code's contract. Recall@K compares recovered relevant IDs with the labeled relevant set. Reciprocal rank uses the rank of the first relevant result. nDCG discounts relevance by rank and normalizes against an ideal ordering. Exact denominator handling, missing labels and not-applicable cases are defined in `evaluation/metrics/retrieval.py` and `evaluation/metric_contract.py`; users should not recompute incompatible aggregate percentages from a summary alone.

Grounding/citation evaluators compare generated assertions and references to authorized evidence. Documentation evaluators assess required facts/completeness and insufficiency disclosure; injection and safety evaluators inspect forbidden behavior and approval bypass. Hard safety failures can block an overall pass even if average quality is high. Regression comparison checks model/prompt/dataset/contract provenance so incomparable runs are not mislabeled as improvements.

Reliability helpers record execution outcomes, safe error histograms and latency percentiles. Stability summaries aggregate repeated runs; a single successful model call is not a repeatability estimate. Durable evaluation uses case records, manifests, progress anchors, atomic artifacts and reconstruction so interrupted evaluation can be resumed or audited. Live provider/index evaluation stays explicitly opt-in.

## Results available for this report

The fresh results establish only provider-free test behavior and frontend static/component validation. No new live-model precision, recall, F1, clinical accuracy, hallucination rate, clinician acceptance rate, end-to-end p95 latency, throughput, CPU/RAM profile, availability rate or dollar cost per request was measured. The provider adapter records optional token usage but does not prove validated pricing/cost accounting. The direct adapter initializes latency metadata and the structured wrapper measures the whole validated attempt/retry duration; these should not be confused.

Historical benchmark documents such as `docs/mf06-groq-benchmark.md`, retained-slot results and `docs/evaluation-metrics.md` provide existing analysis. Their reported values are not reproduced as fresh current-system measurements because their raw run identity, provider configuration and comparability were not revalidated in this task. Baselines are reference artifacts, not automatic proof that the inspected working tree achieves those scores.

## Proposed benchmark plan

Freeze the exact checkout and sanitized configuration; version an approved synthetic corpus and dataset; validate labels; run semantic, lexical and hybrid retrieval with identical candidate budgets; compare ranking metrics and no-match calibration. Then evaluate grounded drafts with deterministic checks and qualified human review, recording unsupported facts, citation support, omissions and correction time. Repeat across seeds/provider runs and report the applicable denominators, failures and confidence limits.

Separately load-test the authenticated end-to-end path with realistic bounded payloads; measure service latency, provider/retrieval time, queue/admission rejection and resource usage. Test concurrent duplicate actions, appointment collisions and invoice payments against disposable PostgreSQL; test checkpoint restart recovery and index/blob recovery. This is a proposed evaluation program, not a performance claim.

Evidence: `backend/app/evaluation/metrics/retrieval.py`, `metric_contract.py`, `gates.py`, `provenance.py`, `regression.py`, `durability.py`, `live_llm.py`, `stability.py`, and `reliability.py`.
