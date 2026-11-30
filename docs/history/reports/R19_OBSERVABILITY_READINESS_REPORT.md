# R19 — process metrics and external readiness

Date: 18 November 2026. Status: PASS for the disposable single-worker deployment.

## Architecture and ownership

`OperationalMetrics` is a standard-library, thread-safe dictionary of bounded operation/outcome/category counters and monotonic duration totals. Its singleton is owned by one Python process and attached to `app.state`. Every process/worker/container has a separate registry; restarts reset it. These values are not a cluster total, persistent history, Prometheus exposition, OpenTelemetry or a centralized monitoring service.

`GET /api/v1/metrics` exposes a JSON snapshot with `scope=single_process`. Labels use the existing closed vocabulary, not patient, request or workflow identifiers. The snapshot contains count and total duration in milliseconds; a consumer may derive a mean, not a percentile. No authentication credential or clinical payload is exported. The endpoint still follows ordinary API traffic controls; readiness probes bypass ingress quotas.

Option B is the operational model: explicitly document the process-local limitations and use an external readiness probe. The JSON endpoint adds useful diagnostic access without implying a deployed metrics aggregation platform. The backend image runs one Uvicorn worker, and Docker's health check probes `/api/v1/ready`, not liveness. Probe every instance separately; a load balancer may hide a failed instance. No alert delivery platform or pager has been configured.

Readiness checks the PostgreSQL checkpoint pool and mandatory traffic-control store. Liveness reports the process is serving. Readiness does not attest to provider availability, model downloads, Elasticsearch/Qdrant index initialization or clinical safety. The actual search client is checked separately by the runtime verifier.

## Controlled execution

Command: `python scripts/verify_stage4_runtime.py` (backend virtualenv used for the first execution). Exit 0. Only labelled Stage 4 containers were stopped/restarted. Evidence: `audit/2026-11-18/stage4-current/runtime.json` and `runtime.log`.

1. Normal: `/health`, `/ready`, `/metrics` all 200; metric scope confirmed.
2. Stop only the disposable project DB: readiness 503 `database_unavailable`; liveness stays 200.
3. External Docker observer changes API health to `unhealthy` after repeated failed readiness probes.
4. Restart the same DB in a `finally` block: readiness returns 200 without API recreation. Pool reconnect backoff is allowed.
5. Stop API gracefully: exit 0, no OOM. Restart it: readiness returns 200 again.
6. Exact scan of all generated private values against API logs: zero matches. Failure responses were checked for the same values and did not disclose them.

The metrics snapshot/totals unit test and startup-cleanup cases passed four tests in the dedicated rerun. The final offline manifest includes the metrics test and all three cleanup cases. The full audited offline run passed 1361 tests plus 14 guards.

## Operations and limits

Use `python scripts/stage4_ops.py probe` for HTTP observations and the project-qualified Compose `ps` command in the runbook for Docker health. The automated failure probe restarts only the disposable DB; do not run it against shared services. The runtime verifier also demonstrates monitoring recovery across API restarts. Persistent readiness history, multi-instance aggregation, remote scraping and alert notification delivery remain NOT TESTED because they are not deployed. Do not sum counters from a load-balanced endpoint or treat a reset as lost clinical work.
