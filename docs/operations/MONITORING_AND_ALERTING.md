# Monitoring and alerting (AUD-038)

Status, 28 November 2026: the application exports Prometheus metrics with
histograms and OpenTelemetry traces (AUD-028), and the configuration below is
written and parsed. **No Prometheus, Alertmanager, Grafana, exporter or
CloudWatch alarm has run.** No on-call destination exists, so today nobody
would be paged.

## What the application exposes

| Endpoint | Auth | Format | Meaning |
| --- | --- | --- | --- |
| `GET /api/v1/health` | none | JSON | Process is serving (`status`, `environment`). |
| `GET /api/v1/ready` | none | JSON; 503 when not ready | Database reachable at the expected schema, and usage controls ready. In staging and production it also fails when usage controls are disabled. |
| `GET /api/v1/metrics/prometheus` | `METRICS_TOKEN` bearer or admin | Prometheus text 0.0.4 | `mediflow_http_requests_total{method,route,status}`, `mediflow_http_request_duration_seconds` (histogram), `mediflow_operation_total` / `mediflow_operation_duration_seconds` (histogram) for the closed operation vocabulary, `mediflow_process_start_time_seconds`. |
| `GET /api/v1/metrics` | `METRICS_TOKEN` bearer or admin | JSON | The same operation counters as JSON (kept for compatibility). |
| OTLP/HTTP traces | n/a | OpenTelemetry | With `TRACING_ENABLED=true` and `TRACING_OTLP_ENDPOINT`: one server span per request (`GET /api/v1/patients/{patient_id}`) and a child span per instrumented operation (`retrieval.hybrid`, `llm.provider`, ...); W3C `traceparent` is honoured. `TRACING_SAMPLE_RATIO` sets head sampling. |
| container stdout | n/a | JSON lines (`backend/app/core/logging.py`) | One `operation.completed` event per request, with `route`, `method`, `http_status`, `duration_ms`, `correlation_id`, and `trace_id`/`span_id` when tracing. An exception adds `exception_type` and `stack` (file:function:line frames). No message text, arguments or payloads. |

Privacy rules the telemetry keeps:

* labels and span names are route **templates**, methods, status codes and
  the closed operation vocabulary; never ids, query strings or free text;
* exception messages never enter spans or logs (they can hold patient data);
  FastAPI's own telemetry, which records raw URLs, query strings and
  exception messages, is switched off (`FASTAPI_NATIVE_TELEMETRY_OFF`);
* counters are per process and reset at restart; `rate()` handles resets and
  each replica is scraped as its own target.

Exact p95 and 5xx rates now come from the histograms and status labels. The
AWS ALB metrics (`TargetResponseTime` p95, `HTTPCode_Target_5XX_Count`)
remain as an independent, edge-side signal.

## Compose: Prometheus stack (`deploy/monitoring/`)

The overlay is started with
`docker compose -f deploy/compose/compose.production.yml -f deploy/monitoring/compose.monitoring.yml --env-file ... up -d`.
It adds these services, all read-only, non-root, with every capability
dropped and no host ports:

* `prometheus`, with 30 days of retention;
* `alertmanager`, which reads the webhook URL from the `oncall_webhook_url`
  secret file;
* `blackbox-exporter`, for HTTP and TLS probes;
* `grafana`, with the Prometheus datasource and the *MediFlow - API overview*
  dashboard provisioned from `deploy/monitoring/grafana/` (admin password from
  the `grafana_admin_password` secret file; reach it through an SSH tunnel);
* `node-exporter`, for host filesystems, plus the backup textfile metrics
  read from the backups volume, mounted read-only.

Scrape jobs (`prometheus.yml`):

* `blackbox_api_health`
* `blackbox_api_ready`
* `blackbox_frontend`
* `blackbox_public_tls`: probes the public HTTPS name. Edit `change-me`.
* `mediflow_api`: `/api/v1/metrics/prometheus`, with the `metrics_token`
  secret file as the bearer token (the same value as the API's `METRICS_TOKEN`)
* `node`

Also add an **external** uptime check of the public URL. A probe that runs on
the same host cannot report the host being down.

## Alerts

| Alert | Source | Condition | Severity |
| --- | --- | --- | --- |
| MediflowApiDown | blackbox `/api/v1/health` | probe failing 2 min | critical |
| MediflowApiNotReady | blackbox `/api/v1/ready` | probe failing 5 min | critical |
| MediflowFrontendDown | blackbox `/login` | failing 3 min | critical |
| MediflowPublicEndpointDown | blackbox HTTPS, TLS 1.2+ | failing 3 min | critical |
| MediflowTlsCertificateExpiresSoon | blackbox | cert expires in under 14 days | warning |
| MediflowApiServerErrorRateHigh | API `mediflow_http_requests_total` | over 5% 5xx for 10 min, at over 0.1 req/s | critical |
| MediflowApiP95LatencyHigh | API latency histogram | p95 of interactive routes over 2 s for 15 min | warning |
| MediflowRetrievalP95High | `retrieval.hybrid` histogram | p95 over 5 s for 15 min (AUD-027) | warning |
| MediflowLlmProviderFailuresHigh | `llm.provider` operations | over 20% failing for 10 min | warning |
| MediflowBackupTooOld | node_exporter textfile | newest verified backup older than 26 h | critical |
| MediflowBackupMetricMissing | node_exporter | no backup metric for 2 h | critical |
| MediflowBackupLastRunFailed | node_exporter | last run failed | warning |
| MediflowDiskSpaceLow / Critical | node_exporter | under 15% / under 5% free | warning / critical |
| MediflowDiskFillsWithin24h | node_exporter | linear prediction | warning |
| MediflowScrapeTargetDown | Prometheus `up` | target down 5 min | warning |

AWS alarms (`deploy/terraform/modules/observability`) all notify one
KMS-encrypted SNS topic:

* `api-down`: running API tasks below 1;
* `frontend-no-healthy-targets`;
* `5xx-rate`: ALB target 5xx over 5% for 10 min;
* `alb-5xx`;
* `latency-p95`: ALB p95 over 2 s for 15 min;
* `api-5xx-logged`: log metric filter;
* `backup-job-failed`;
* `backup-older-than-26h`: no completed AWS Backup job in 26 hourly buckets;
* `db-cpu`, `db-free-storage`, `db-freeable-memory`, `db-connections`;
* `maintenance-not-started`: scheduler dead-letter queue;
* `search-cluster-red`: only when OpenSearch is enabled.

The `mediflow-<env>` CloudWatch dashboard shows:

* requests and 5xx;
* p50, p95 and p99 latency;
* ECS CPU and memory;
* RDS;
* logged API 5xx;
* backup jobs.

NFR-001 sets p95 targets of 2 s for retrieval and 8 s for a complete draft.
The single 2 s ALB threshold mixes both kinds of request, so tune it per
route once staging traffic exists.

## Runbooks

### MediflowApiDown

1. Run `$C ps api` and `$C logs --tail 200 api`. On AWS, check the ECS
   service events and the `/mediflow/<env>/api` log group.
2. A `database.startup` refusal means the database is unreachable, at the
   wrong schema (run `migrate`), or the API is logging in as a privileged
   role (the AUD-039 guard).
3. A `secrets.load.failed` event means a missing or unreadable secret file.
4. Restart only after the cause is understood: `$C up -d api`.

### MediflowApiNotReady

`/api/v1/ready` returns 503 when the database check or the usage-control
store fails. Check:

* database health, connection count and disk;
* the traffic store under `/var/lib/mediflow` (`api-data` volume) is
  writable;
* `python -m app.usage_controls status` (read-only) inside the container.

### MediflowApiServerErrorRateHigh

This alert is approximate (see above). Confirm it from the access log or the
ALB metrics, then use the API logs. Group by `route` and `error_category`,
and follow one `correlation_id` end to end. Typical causes are LLM provider
errors, database errors, and search-tier outages (`dependency_unavailable`).

### Backup alerts

See [BACKUP_AND_RESTORE.md](BACKUP_AND_RESTORE.md#backup-alert).

## Gaps

These items are not done.

1. **No on-call receiver.** Alertmanager has a placeholder webhook and SNS
   has optional email subscriptions. Choose a pager and name the people
   on call.
2. **No trace backend is deployed.** The API exports OTLP traces when
   `TRACING_ENABLED`; an OpenTelemetry Collector (or AWS X-Ray via the ADOT
   collector) must be run to receive and store them.
3. **No log aggregation for compose.** Logs stay in Docker `json-file`
   (20 MB times 5 per container). NFR-012 asks for central, structured,
   correlated logging. On AWS, CloudWatch Logs provides it.
4. **The maintenance job has no metric.** Only its container healthcheck
   (compose) and the scheduler dead-letter alarm (AWS) cover it.
5. **Never executed:** `promtool check config/rules`, `amtool check-config`,
   the exporters, and the CloudWatch alarms. The YAML files were only parsed
   and structure-checked locally.
