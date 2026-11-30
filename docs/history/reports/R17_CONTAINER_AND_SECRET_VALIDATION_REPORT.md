# R17 — application containers and production secrets

Date: 18 November 2026. Container build, scratch startup and negative secret tests: PASS. No image was published or deployed remotely.

## Changes

- `backend/Dockerfile`: Python 3.12 slim build/runtime stages; compiler headers confined to builder; runtime UID 10001, writable application-data directory, explicit production default, exec-based Uvicorn with proxy headers disabled, unbuffered logs, readiness health check, no automatic schema migration. CPU-only PyTorch avoids unnecessary CUDA runtime packages. Runtime dependency versions are constrained by `constraints-runtime-py312-linux.txt`.
- Fixed migration discovery by making application source and Alembic files coexist under `/app`. The earlier retained image exited 3 because site-packages-relative migration discovery found no heads.
- `backend/docker-entrypoint.sh`: validates configuration before local store initialization, supports explicit operator commands, and uses exec for graceful signals.
- `frontend/Dockerfile` and Next config: separate non-root Node image, standalone server output, static/public assets, no development dependency tree in runtime, HTTP health check. Runtime `BACKEND_API_URL` points at the API service.
- Docker ignore files exclude environment files, PostgreSQL data, patient/model data, caches, local runtime stores, tests and audit artifacts as appropriate. Templates are examples only; actual secrets remain ignored.
- Settings reject missing/default/placeholder/short/repetitive signing and traffic secrets in staging/production. JWT minimums depend on the algorithm. Database validation requires the psycopg PostgreSQL driver, host, database, user and a nontrivial explicit password; rejects weak defaults, malformed URLs and query overrides that could replace checked credentials. Error inputs are suppressed in string/JSON/error-list diagnostics; database/JWT/traffic/password fields are excluded from repr where applicable. Elasticsearch credentials must be a complete pair. Test/development synthetic mode remains explicit; production cannot use it through a secondary validation switch.

## Executed evidence

`docker build -t mediflow-api:stage4-verified backend`: exit 0 (CPU build). `docker build -t mediflow-frontend:stage4-verified frontend`: exit 0. Initial CPU build manifest `sha256:add22cb559244b292e54401a50952f97ea837b7dffcb2e997e1f7c42c326e041`; initial frontend manifest `sha256:eac914ca3c6985bcb962d69ef941d6545526ee0c021534c21bb0fe34e5150256`. Final pinned manifests: backend `sha256:a065c616db5e6ea33d1a77bba733b1eadb9fa91c4e6ac070c9259ca347528ccc`; frontend `sha256:5020381ad77f51bb1f7badd277f8d125aa91ec725844c756d059b6a45704c473`. Both final builds exited 0. Sizes approximately 2.33 GB and 428 MB before registry compression. The ML dependencies still dominate the backend. The earlier GPU download attempt was intentionally stopped and its log retained.

`python scripts/stage4_ops.py migrate`, `start`, `ui`: exit 0. The API migrated only the project-local scratch DB (`127.0.0.1:5565`, container connection `db:5432/mediflow_stage4`), reached Alembic `5a1f8c3b7d29`, passed startup identity verification and served health/readiness/metrics 200. Both containers became healthy. No provider credential was supplied. The test DB on 5566 is separate.

`python scripts/verify_container_rejection.py`: exit 0. Actual image entrypoint tests, with network disabled and synthetic credentials:

- Missing JWT: exit 1; placeholder JWT: exit 1.
- Missing traffic secret: exit 1; placeholder traffic secret: exit 1.
- Missing database URL: exit 1; default database password: exit 1; malformed database URL: exit 1.
- Valid secrets but unreachable database: exit 3, safe startup refusal.

All eight rejected startup. No generated private credential appeared in their captured logs. Additional settings tests initially: 24 passed, exit 0; the final offline suite includes the additional accepted-TLS-options regression (1361 passed plus 14 guards); startup cleanup and metrics view unit rerun: four passed, exit 0. Runtime UID, graceful shutdown, restart/recovery and log safety are recorded in `runtime.json` and the final execution report.

## Limits

Dependencies and setuptools build tooling are version-constrained, and Python/Node base images use observed immutable digests. Repeated local builds are recorded in the execution report; a completely cache-free independent-host build and hosted build remain NOT TESTED. No claim of bit-identical OCI digests or a fully content-addressed package supply chain is made. A healthy API does not certify model caches, RAG ingestion or a live AI provider; those integrations have independent checks. Persistent data is under the dedicated application volume. Port 5543 and all pre-existing volumes were untouched.

Final `python scripts/verify_final_image.py`: exit 0. Actual final image accepted explicit TLS settings, ran as UID 10001, reported torch 2.15.0+cpu and zero CUDA/NVIDIA/Triton distributions, served API probes 200 and frontend 200, and proxied a deliberately invalid login as backend 401. The eight entrypoint rejection cases passed again. Final safe stop exited 0; four named volumes were retained.
