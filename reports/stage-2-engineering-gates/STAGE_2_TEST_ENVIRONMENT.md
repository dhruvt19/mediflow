# Stage 2 isolated test environment

Status: PASS for locally executed fresh provisioning and scoped cleanup; exact-head hosted execution remains pending.

Run from backend: `python -m phase12_e2e.ephemeral_environment --suite connected --evidence-dir ../reports/ci/connected`. Repeat with lifecycle, security and transport. This is a new explicit path; it does not redirect the fixed protected lifecycle runner or weaken its original target checks.

Each run generates a nonce, database credentials and JWT signing material, creates pinned PostgreSQL 16.15 with memory-backed data at a high loopback-only port, records exact container/image/cluster identity, validates labels/bindings/mount type, then runs its own migrations/checkpoint setup and synthetic preservation baseline. The receipt is private. Cleanup verifies identity again and removes only the new tmpfs container. Protected ports 5432/5433/5434/5543/5545 and 5560–5566 are rejected before any service contact. Sixteen ownership/target guard cases were added to the ordinary offline selection.

Connected/lifecycle/security also create new authenticated Elasticsearch and Qdrant containers with tmpfs data and loopback high ports. Query and ingestion identities are separate and restricted to the run's namespace; the ES SDK plumbing test has its own test role. Data is the committed 20-document, 43-chunk synthetic corpus. Actual ingestion reports 43 vector and 43 lexical upserts with both backends healthy. No live patient data, developer private account or shared application corpus is used.

Real retrieval uses BAAI/bge-small-en-v1.5 revision `5c38ec7c405ec4b44b94cc5a9bb96e735b38267a` and cross-encoder/ms-marco-MiniLM-L-6-v2 revision `233902d25c440f23af6f7d6e94d2946bac0bee0a`. All 16 selected public model files are checked for size and upstream identity: safetensor weights have SHA256; small Git-backed files have their upstream Git blob SHA1. Downloads explicitly use no token and no developer cache. No pickle model or remote-code opt-in is introduced.

Executed local results: connected 28 passes using actual local models; separate SDK plumbing 5 passes explicitly using hash embedding/fake LLM fixtures; lifecycle 23 passes; security 199 passes; transport 1 Python wrapper pass executing the actual frontend integration. Required JUnit evidence has no skipped tests. The transport report proves same-key retry creates one patient and one creation audit. Database preservation invariants and owned-resource cleanup pass.

The initial connected attempt without RAG failed four tests and was retained. A low-port allocation attempt failed the guard; allocation was corrected to the IANA high range. A lifecycle compatibility failure was fixed with an ownership-preserving missing-namespace probe. A public-model network timeout and Docker engine exit were retained as failed attempts. None were relabelled PASS or silently excluded. Current successful runs have their own evidence directories.

The 5543 direct-pytest refusal was also retained; no protected DDL ran. Use `run_offline_tests.py` for ordinary tests and the receipt-bound entry point for connected tests. Private generated receipts/model caches are retained locally for diagnosis; published evidence must not include access-bearing receipts. Newly created service containers/tmpfs data are removed and recorded. Original uncertain provider leases stay retained, and Stage 2 dispatched zero hosted-provider calls.

Hosted run 44955251998 independently passed connected (28), SDK plumbing (5), lifecycle (23), security (199) and transport (1), all without skips/failures/errors. Actual local-model integrity, database invariants, same-key transport behavior and cleanup receipts remain in its acceptance artifact. This does not execute a hosted LLM provider.
