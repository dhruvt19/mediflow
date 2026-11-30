# Production NFR checklist (AUD-038)

Finding AUD-038: production platform prerequisites are absent. These are the
deployment target, TLS, SSO/MFA, monitoring, automated backups and DR.
**Acceptance: a staging environment passes this checklist and a restore
drill.**

**Acceptance status, 28 November 2026: NOT MET.** No staging environment
exists, and this work cannot deploy one (the owner chose to keep it
deploy-ready). The repository is deploy-ready for most items, a real restore
drill passed locally, and SSO/MFA, Prometheus metrics with histograms,
OpenTelemetry tracing and a separate model-serving tier are now in the code.
A staging deployment remains open.

Status values:

* **Done locally**: implemented and verified by a command that actually ran
  on 27 November 2026 (on a workstation, not on staging).
* **Ready, not deployed**: implemented as configuration or IaC, and checked
  only statically.
* **Not done**: missing.
* **Out of scope**: not part of AUD-038.

NFR IDs are from `REQUIREMENTS_TRACEABILITY.md`.

## Requirements

| NFR | Control | Evidence | Status |
| --- | --- | --- | --- |
| **NFR-005** TLS 1.2+ in transit (edge) | nginx: `ssl_protocols TLSv1.2 TLSv1.3`, Mozilla intermediate ciphers, HSTS 2 y, 80 to 301 to a fixed host, unknown SNI rejected. ALB: `ELBSecurityPolicy-TLS13-1-2-2021-06`, HTTP to HTTPS redirect, host-only rule | `deploy/compose/proxy/`, `deploy/terraform/modules/alb`; compose `config` passes. `nginx -t` **not run** (no nginx image offline) | Ready, not deployed |
| NFR-005 TLS in transit (internal) | AWS: `rds.force_ssl=1`, URLs with `sslmode=require`; EFS TLS enforced by policy; OpenSearch HTTPS only, node-to-node TLS. Compose: plain TCP on internal Docker networks | `modules/database`, `modules/secrets`, `modules/storage` | AWS ready, not deployed. **Not done:** server-certificate verification (`verify-full` needs the RDS CA in the image); TLS inside the compose host |
| **NFR-005** AES-256 at rest | AWS: KMS CMKs with rotation for RDS, Performance Insights, EFS, OpenSearch, AWS Backup, Secrets Manager, CloudWatch Logs, SNS, SQS, ECR | `modules/kms` and every module above | AWS ready, not deployed. Compose: **Not done** (host disk encryption is a documented prerequisite that the repository cannot enforce) |
| **NFR-006** Hospital SSO/OIDC + MFA | Cognito user pool: `mfa_configuration = "ON"` (TOTP), admin-only sign-up, groups `admin` and `doctor`, confidential BFF client, code flow. Application: BFF Authorization Code + PKCE (`/api/auth/oidc/start`, `/api/auth/oidc/callback`, signed state cookie); API `POST /api/v1/auth/oidc/exchange` verifies the ID token against the JWKS (asymmetric algorithms only, `iss`, `aud`/`azp`, time, nonce, verified email, `amr` MFA), links admin-created accounts by `iss`+`sub`, never creates users, single-use tokens, rate-limited like login | `modules/cognito`, [SSO.md](SSO.md); `backend/tests/test_oidc_verifier.py`, `test_oidc_sign_in_rate_limit.py`, `test_auth_oidc.py`; `frontend/tests/oidc-routes.test.ts`, `oidc-login-page.test.tsx` | Done locally (code + tests), not deployed. No real IdP contacted. Cognito ID tokens carry no `amr`: `OIDC_REQUIRE_MFA=false` only with the enforcing pool. Staging `callback_urls` now name `/api/auth/oidc/callback`. Federated MFA must be enforced at the upstream IdP |
| **NFR-007** Fine-grained authorization (platform side) | Least-privilege DB logins: the API cannot DDL; append-only tables cannot be updated; the backup login is read-only. API refuses an owner login in staging and production | `migrate` smoke run (exit 0, 30 tables granted). Rehearsal: `DROP TABLE` as the API login refused ("must be owner"); INSERT as the backup login refused ("read-only transaction"). API started as `mediflow_app` in production mode | Done locally |
| **NFR-003** 99.5% uptime | Healthchecks and restart policies; ECS service replacement and circuit breaker; RDS Multi-AZ; 2 frontend tasks over 3 AZs | compose smoke: 7 services `healthy`; `modules/ecs_service`, `modules/database` | Ready, not deployed. **Not done:** API HA (one task, because the usage-control store is a per-host SQLite file); SLO measurement |
| **NFR-001** p95 latency budgets | ALB `TargetResponseTime` p95 alarm; dashboard p50/p95/p99; application latency histograms with `MediflowApiP95LatencyHigh` / `MediflowRetrievalP95High` (AUD-028) | `modules/observability`, `deploy/monitoring/rules`, `backend/tests/test_observability_export.py`; retrieval measured in [RAG_PERFORMANCE.md](RAG_PERFORMANCE.md) | Ready, not deployed. **Not met for retrieval:** p95 ≈ 13 s at 10 concurrent on the 8-core workstation; the 2 s target needs model-serving hardware (AUD-027) |
| **NFR-002** Horizontal scaling | Stateless frontend scales by `desired_count` | `modules/ecs_service` | **Not done** for the API (single-host usage controls, see NFR-003) and search |
| **NFR-011** Real-time latency/error dashboards and alerts | Application `/api/v1/metrics/prometheus` (protected; histograms, route templates, status codes) and OpenTelemetry traces (AUD-028); Prometheus rules (16 alerts) with blackbox and node_exporter; Grafana dashboard provisioned; CloudWatch alarms, dashboard and SNS | `deploy/monitoring/`, `modules/observability`, `backend/tests/test_metrics_access.py`, `test_observability_export.py`. YAML/JSON parsed; overlay `config` passes | Ready, not deployed. **Not done:** on-call receiver; trace collector; `promtool`/`amtool` checks |
| **NFR-012** Central structured, correlated logging | JSON logs with correlation IDs (existing); CloudWatch log groups with KMS and retention; API 5xx metric filter; proxy JSON access log without query strings | `modules/ecs_service`, `modules/observability`, `proxy/nginx.conf` | AWS ready, not deployed. Compose: **Not done** (no aggregation; local `json-file` rotation only) |
| **NFR-013** PostgreSQL RPO 15 min or less, RTO 4 h or less | AWS: RDS PITR (14 d) plus AWS Backup. Compose: daily dump (RPO 24 h) | Local drill: database RTO **16.55 s** on a tiny synthetic set (`restore-drill-2026-11-27.log`) | AWS ready, not deployed. Compose **does not meet** the RPO. **Not done:** RTO measured on staging with realistic data |
| **NFR-014** Daily full backup + continuous WAL | Compose `backup` service: daily `pg_dump -Fc`, exported-snapshot row counts, checksum, retention, attachment archive, metrics. AWS: daily and weekly AWS Backup, PITR, ap-south-2 copy | Rehearsal: 3 runs, retention pruned as configured, `--check` exit 0. Compose smoke: first backup and healthy | Daily full: done locally. Continuous WAL: AWS ready, not deployed; compose **Not done** |
| **NFR-004** Recovery without data loss | Verified restore; point-in-time evidence (the post-backup write correctly absent) | `restore-drill-2026-11-27.log` | Done locally (database restore mechanics). **Not done:** staging drill |
| **NFR-008** Healthcare safeguards (platform) | WAF (SizeRestrictions_BODY counted, not blocked; no sampled requests); no PHI in proxy logs (`$uri`); vault lock option; deletion protection | `modules/alb`, `proxy/nginx.conf`, `modules/backup` | Ready, not deployed |
| NFR-009, NFR-015, NFR-016, NFR-017 (UI) | n/a | n/a | Out of scope |
| **NFR-010** Independently deployable agents | n/a for AUD-038 (separate ECS services exist only for frontend, api and jobs) | n/a | Out of scope |

## AUD-038 items

| Item | Control | Status |
| --- | --- | --- |
| Deployment target | Compose production stack, plus Terraform for AWS ap-south-1 (VPC, RDS, ECS Fargate, ALB, Cognito, CloudWatch, AWS Backup, EFS, optional OpenSearch) | Compose: smoke-tested except the proxy. Terraform: written, **unvalidated** (no `terraform` binary) |
| TLS termination | nginx proxy / ALB | Ready, not deployed |
| At-rest encryption configuration | KMS everywhere on AWS | Ready, not deployed |
| SSO/MFA | Cognito pool with MFA required; OIDC code flow + PKCE in the BFF, ID token verification and account linking in the API ([SSO.md](SSO.md)) | Done locally (code + tests), not deployed |
| Alerting and dashboards | Prometheus rules and CloudWatch alarms plus a dashboard | Ready, not deployed; no on-call |
| Automated backups | compose `backup` service; AWS Backup | Done locally / ready |
| DR | `DISASTER_RECOVERY.md`, DR-region copies | Plan only; region failover not rehearsed |
| Secrets as files, never inline | Compose secrets + `with-secrets.sh`; Secrets Manager | Done locally (smoke: only `*_FILE` paths in container config) |
| Container hardening | read-only rootfs, `cap_drop: [ALL]`, `no-new-privileges`, non-root, resource and pid limits | Done locally for db, backup, migrate, maintenance, api, frontend (`CapEff: 0000000000000000`; writes to `/` refused). Elasticsearch and Qdrant are not read-only. Proxy not run |
| Network isolation | Only the proxy has host ports; `web`, `app` and `data` networks are internal | Done locally (rendered config shows ports only on the proxy; `db` has no egress; `api` has egress by design) |
| Image pinning | PostgreSQL, Elasticsearch and Qdrant by digest; ECS refuses non-digest images | Partly. Proxy and monitoring images are pinned by tag only |
| Maintenance job | compose `maintenance` loop (hourly); EventBridge Scheduler (AWS) | Done locally (purge ran, healthcheck `healthy`) / ready |

## Commands run for this checklist (27 November 2026)

| Command | Result |
| --- | --- |
| `docker compose -f deploy/compose/compose.production.yml --env-file deploy/compose/production.env.example config --quiet` | exit 0. Without an env file it fails closed: "required variable MEDIFLOW_SECRETS_DIR is missing" |
| Rendered-config audit (Python over `config` output) | Only `proxy` publishes ports (80 to 8080, 443 to 8443). `web`, `app` and `data` are internal. Every service has `cap_drop: [ALL]` and no-new-privileges. No inline secret environment variable |
| `docker compose ... -f deploy/monitoring/compose.monitoring.yml config --quiet` | exit 0 |
| Compose smoke (`-p mediflow-aud038-smoke`, local images, throwaway secrets) | migrate exit 0. db, migrate, backup, maintenance, elasticsearch, qdrant, api and frontend healthy. Proxy not started (no image). Removed with `down -v` |
| `python scripts/ops/rehearse_restore_drill.py --log docs/operations/restore-drill-2026-11-27.log` | REHEARSAL: PASS. Drill PASS (RTO 16.55 s). Protected-port drill refused (exit 2). Tampered-dump drill FAIL (exit 1) |
| `ruff check` (backend rule set plus N, S, W) and `ruff format` on the new Python | All checks passed |
| YAML parse and rule-structure check of `deploy/monitoring/*.yml` | 14 alerts and 2 recording rules, structure OK |
| Custom Terraform cross-reference check (balanced braces; every `var.`, `local.` and `module.x.y` resolves; module arguments match the declared variables) | 14 directories, 56 files: no problems. **This is not `terraform validate`** |
| `generate_compose_secrets.py`: generate, rerun, in-repo path, `--only qdrant` | 13 files generated; rerun refused; in-repo refused; rotation wrote 2 files |

Not run, because the tool or image is unavailable offline and installing it
was not allowed:

* `terraform fmt`, `terraform validate` and `terraform plan`;
* `tflint`;
* `nginx -t`;
* `promtool`;
* `amtool`;
* a live Prometheus, json_exporter, blackbox_exporter or node_exporter.
