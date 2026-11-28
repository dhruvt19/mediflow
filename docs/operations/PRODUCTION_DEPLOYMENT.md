# MediFlow production deployment (AUD-038)

Status, 27 November 2026: **ready to deploy, not deployed.** Nothing in this
document has run against a real staging or production environment. What was
verified, and how, is recorded in [NFR_CHECKLIST.md](NFR_CHECKLIST.md). The
open work is listed under [What is still missing](#what-is-still-missing).

There are two deployment targets:

| Target | Files | Fit |
| --- | --- | --- |
| A. Single Linux host, Docker Compose | `deploy/compose/`, `deploy/monitoring/` | Pilot or interim. Daily logical backups give an RPO of 24 h, which does **not** meet NFR-013 (RPO 15 min). |
| B. AWS ap-south-1, ECS Fargate + RDS | `deploy/terraform/` | The selected target (`docs/stage-0/PRODUCTION_REFERENCE_ARCHITECTURE.md`). The HCL has not been validated with `terraform`. |

## Architecture in one picture

```
client --HTTPS--> proxy / ALB  (TLS 1.2+1.3, HSTS, 80 -> 301, size + rate limits)
                    |
                    v
              frontend (Next.js BFF, :3000)          internal network "web" / app subnets
                    |  BACKEND_API_URL, X-Forwarded-For from the edge
                    v
              api (FastAPI, :8000) --egress--> LLM provider
                    |  \--internal network "models"--> models (embeddings + reranker, :8090)
                    |
     +--------------+---------------+-----------------+
     v              v               v                 v
 PostgreSQL 16   Elasticsearch    Qdrant      patient files (volume / EFS)
     ^
     | owner login: migrate (one-shot)   app login: api, maintenance   read-only: backup
```

The `models` service (AUD-027, `python -m app.model_server`) runs the embedding
model and the cross-encoder for the API. It uses the API image but holds none of
the API's secrets, has no egress, and reads the models from a read-only volume.
Sizing and scaling: [RAG_PERFORMANCE.md](RAG_PERFORMANCE.md#scaling-the-model-tier).

Only the proxy (compose) or the ALB (AWS) is reachable from outside. The
database tier has no route to the internet. The API keeps outbound access
because it calls the LLM provider. Restricting that egress to an allow-list is
still open work.

## Database logins

| Login | Created by | Used by | Can do |
| --- | --- | --- | --- |
| `mediflow_owner` | the PostgreSQL image (`POSTGRES_USER`) or RDS (master user) | `migrate` only, through `MIGRATION_DATABASE_URL` | DDL and ownership. On compose it is a superuser; on RDS it is `rds_superuser`. |
| `mediflow_app` | `python -m app.db.provision_roles --role mediflow_app` | api, maintenance, through `DATABASE_URL` | Row reads and writes only. Append-only tables allow `SELECT`/`INSERT` only, and `alembic_version` is read-only (AUD-039). |
| `mediflow_backup` | `deploy/compose/bin/provision_backup_role.py` | the compose `backup` service | `pg_read_all_data` only. Every session is `default_transaction_read_only`. |

Rules the tools enforce, which the deployment must respect:

* `MIGRATION_DATABASE_URL` must name the **same** host, port and database as
  `DATABASE_URL`. Otherwise Alembic, checkpoint setup and role provisioning
  refuse to run (`backend/app/db/safety.py`, `schema_change_url`).
* In `APP_ENV=staging` or `production` the API refuses to start as a
  superuser or table owner (`requires_least_privilege_database`), and refuses
  missing or placeholder secrets (`backend/app/core/config.py`).
* The API never migrates on startup (`backend/app/db/startup.py`) and never
  creates checkpoint tables in staging or production
  (`CHECKPOINT_AUTO_SETUP=false`). `migrate` does both.
* The settings validation runs in every backend process, `migrate` and the
  purge job included. Those processes therefore also receive
  `JWT_SECRET_KEY` and `TRAFFIC_KEY_SECRET`, even though they never use them.
  The `models` service is the exception: `python -m app.model_server` has its
  own settings (`backend/app/model_server/settings.py`) and receives only
  `model_server_token`, which it requires (32+ characters) outside
  development and test.

## Target A: single host with Docker Compose

### Host prerequisites (not provided by this repository)

* Linux with Docker Engine 25 or later and the Compose v2 plugin. The
  compose file uses `deploy.resources.limits.pids`, `depends_on` with
  `service_completed_successfully`, and YAML merge keys.
* **Full-disk encryption** (for example LUKS) on the volumes that hold
  `/var/lib/docker`. NFR-005 requires AES-256 at rest, and the compose stack
  stores everything in Docker volumes.
* `vm.max_map_count=262144` and swap disabled, for Elasticsearch.
* A host firewall that allows only 80 and 443 inbound, and SSH from the
  operators' addresses.
* A TLS certificate and key for `MEDIFLOW_PUBLIC_HOSTNAME`, in
  `MEDIFLOW_TLS_CERT_DIR` as `fullchain.pem` and `privkey.pem`, readable by
  uid 101. Renewal is out of band. After the files are replaced, run
  `docker compose ... exec proxy nginx -s reload`.
* NTP, unattended security updates, and off-host shipping of backups (see
  [BACKUP_AND_RESTORE.md](BACKUP_AND_RESTORE.md)).

### Secrets

Every credential is a file in `MEDIFLOW_SECRETS_DIR`, mounted as a Compose
secret under `/run/secrets/`. Nothing is passed inline. MediFlow reads
settings from environment variables only, so the backend, Elasticsearch and
Qdrant containers start through `deploy/compose/bin/with-secrets.sh`. For
each `NAME_FILE=/run/secrets/x` the wrapper exports `NAME`, with the value
visible only to the process it executes. `docker inspect` and
`docker compose exec` see the `_FILE` path, never the value.

```sh
python3 scripts/ops/generate_compose_secrets.py --output /etc/mediflow/secrets
# then, as root, write the provider key without a trailing newline:
printf '%s' "$PROVIDER_KEY" > /etc/mediflow/secrets/llm_api_key
chmod 0444 /etc/mediflow/secrets/llm_api_key
```

`generate_compose_secrets.py` does not create `model_server_token` yet
(AUD-027 added it). Create it once, as root, without a trailing newline:

```sh
python3 -c "import secrets,sys; sys.stdout.write(secrets.token_urlsafe(48))" \
    > /etc/mediflow/secrets/model_server_token
chmod 0444 /etc/mediflow/secrets/model_server_token
```

Rotate it by writing a new value and restarting both sides together:
`$C up -d models api`.

The generator refuses a directory inside the repository and never
overwrites a file. It builds the two database URLs from the passwords it
generates, and signs the Qdrant query and ingestion JWTs (`r` and `rw` on
`mediflow_knowledge`) with the Qdrant API key. On POSIX hosts it makes the
directory `0700` and the files `0444`. Compose bind-mounts file secrets with
their host mode, and the containers run as uid 70, 101, 1000, 10001 and
65532. Rotate the Qdrant JWTs before they expire (30 days by default):
`generate_compose_secrets.py --output <dir> --only qdrant`, then
`docker compose ... up -d api`.

| File | Consumed by |
| --- | --- |
| `postgres_owner_password` | db (`POSTGRES_PASSWORD_FILE`) |
| `migration_database_url` | migrate |
| `database_url` | api, migrate, maintenance |
| `app_db_password` | migrate (`provision_roles` sets it on `mediflow_app`) |
| `backup_db_password` | migrate (sets it), backup (logs in) |
| `jwt_secret_key`, `traffic_key_secret` | api, migrate, maintenance |
| `elastic_password` | elasticsearch (bootstrap superuser; healthcheck) |
| `elasticsearch_password`, `elasticsearch_ingestion_password` | api |
| `qdrant_api_key` | qdrant (admin key; signs the JWTs) |
| `qdrant_query_key`, `qdrant_ingestion_key` | api |
| `llm_api_key` | api (written by the operator) |
| `model_server_token` | api (presents it), models (checks it); at least 32 characters |
| `oncall_webhook_url` | alertmanager (monitoring overlay only) |

### Images

Build the images from the reviewed commit, push them to a private registry,
and pin them **by digest** in the env file. For example:
`registry.example.org/mediflow/api:1.4.0@sha256:<64 hex>`. Get the digest
with `docker buildx imagetools inspect <ref>` after the push.

The compose file pins three third-party images by digest, verified from the
local copies on 27 November 2026:

* `postgres:16-alpine@sha256:cf78e766...` (PostgreSQL 16.15);
* `elasticsearch:8.19.3@sha256:bbac63ec...`;
* `qdrant:v1.19.1@sha256:12364fe8...`.

The proxy (`nginxinc/nginx-unprivileged:1.28.0-alpine`) and the monitoring
images are pinned **by tag only**. None of them was available offline, so no
digest could be checked. Resolve and pin their digests before go-live.

### Deploy order

Set `C="docker compose -f deploy/compose/compose.production.yml --env-file /etc/mediflow/production.env"`.

1. **Validate:** `$C config --quiet`. Compose fails closed when a required
   variable is unset.
2. **Database:** `$C up -d --wait db`.
3. **Schema and roles:** `$C up --no-deps --exit-code-from migrate migrate`.
   `deploy/compose/bin/migrate.sh` runs these steps in order:
   `alembic upgrade head`, `python -m app.db.setup_checkpoints`,
   `python -m app.db.provision_roles --role mediflow_app`, and
   `provision_backup_role.py --role mediflow_backup`. Every step is idempotent.
   A non-zero exit stops the deploy, because `api`, `maintenance` and `backup`
   depend on `service_completed_successfully`.
4. **Search:** `$C up -d --wait elasticsearch qdrant`. Then create the
   Elasticsearch users and roles once, as the `elastic` superuser:
   * `mediflow_app` gets `read` and `view_index_metadata` on
     `mediflow_knowledge`;
   * `mediflow_ingestion` gets `read`, `write`, `create_index` and `manage`
     on `mediflow_knowledge`.

   `scripts/stage4_ops.py`, `provision_search()`, shows the exact API calls.
   Their passwords are the `elasticsearch_*` secret files.
5. **Models:** seed the `model-cache` volume (the `models` service runs with
   `HF_HUB_OFFLINE=1` and `RAG_MODELS_LOCAL_FILES_ONLY=true`, and mounts the
   volume read-only). Run a one-off container of the API image on the egress
   network with `HF_HUB_OFFLINE=0` that loads `BAAI/bge-small-en-v1.5` at
   revision `5c38ec7c405ec4b44b94cc5a9bb96e735b38267a` and
   `cross-encoder/ms-marco-MiniLM-L-6-v2` at revision
   `233902d25c440f23af6f7d6e94d2946bac0bee0a` (the locked revisions, with
   file checksums, in `backend/phase12_e2e/model-lock.json`). Then
   `$C up -d --wait models`:
   it becomes healthy only once both models are loaded at those revisions.
   Without the models it stays unhealthy and the API does not start. This
   seeding step has not been rehearsed.

   The revisions are set by `MEDIFLOW_EMBEDDING_MODEL_REVISION` and
   `MEDIFLOW_RERANKER_MODEL_REVISION` (defaults: the locked ones). Outside
   compose, set `EMBEDDING_MODEL_REVISION`, `RERANKER_MODEL_REVISION` and
   `RAG_MODELS_LOCAL_FILES_ONLY=true` on whichever process loads the models
   (the `models` service, or the API when `MODEL_SERVER_URL` is unset).
   Changing a revision or a model means re-seeding the cache **and** re-running
   step 9: retrieval refuses a knowledge index built with another embedding
   model (`knowledge_embedding_model_mismatch`, AUD-051).
6. **Application:** `$C up -d --wait api frontend maintenance backup`.
7. **Edge:** `$C up -d --wait proxy`.
8. **First administrator** (once):
   `$C run --rm --no-deps api /app/docker-entrypoint.sh python -m app.provision_admin --email ... --full-name ...`.
9. **Knowledge index:** `$C run --rm --no-deps api /app/docker-entrypoint.sh python -m app.rag.cli ingest`.
   Ingestion embeds through the `models` service, records the embedding model
   and dimension on the new generation, and brings an older Elasticsearch index
   up to the current mapping (the `section.text` field, AUD-051). The API's
   query path never creates the Qdrant collection or the Elasticsearch index;
   until this step has run, retrieval answers 503 `knowledge_not_initialized`.
10. **Verify:**
    * `curl -sI http://<host>/` returns `301` to `https://<host>/`;
    * `curl -s https://<host>/login` returns `200` and a
      `Strict-Transport-Security` header;
    * an unknown SNI is refused;
    * `$C ps` shows every service `healthy`;
    * `$C exec backup /bin/sh /opt/mediflow/backup/backup.sh --check` exits 0.
11. **Monitoring:** `$C -f deploy/monitoring/compose.monitoring.yml up -d`
    (add `-f` to the same command). First replace the `change-me` host name
    in `deploy/monitoring/prometheus.yml` and create the `oncall_webhook_url`
    secret.

### What was rehearsed locally (27 Nov 2026)

The stack ran with throwaway secrets under the project name
`mediflow-aud038-smoke`. It used the locally built `mediflow-backend:aud036`
and `mediflow-frontend:aud036` images. The smoke run was removed afterwards
with `down -v`. Results:

* `migrate` exited 0. It ran all 24 migrations to `f3d6b8e2a915`, set up the
  checkpoint schema at version 9, granted `mediflow_app` on 30 tables, and
  gave `mediflow_backup` read-all-data.
* `api`, `frontend`, `db`, `backup`, `maintenance`, `elasticsearch` and
  `qdrant` reached `healthy`.
* The API was in production mode as `mediflow_app`, with
  `/api/v1/ready = {"database":"ready","usage_controls":"ready",...}`.
* The BFF reached the API, and `/login` returned `200` with a CSP header.
* `backup` wrote a verified dump, and `--check` exited 0.
* The purge job ran.
* uid and capability checks inside the containers returned
  `CapEff: 0000000000000000`. The read-only root filesystem refused writes.
* `db` had no egress (DNS for the internet failed). `api` had egress.

The `proxy` service was **not** started: the nginx image is not available
offline, so `nginx -t` has never run against `deploy/compose/proxy/`. The
smoke run found and fixed two defects:

* Elasticsearch rejects `ELASTIC_PASSWORD_FILE` unless the file mode is
  0400/0600. The wrapper now exports the password instead.
* Dotted Elasticsearch settings were dropped by `/bin/sh`, which silently
  re-enabled TLS auto-configuration. They now use the `ES_SETTING_*` form.

## Target B: AWS staging (`deploy/terraform/environments/staging`)

The modules are under `deploy/terraform/modules/`:

* `network`: VPC with public, app and data subnet tiers over three AZs, NAT,
  flow logs, VPC endpoints;
* `kms`: data, secrets and logs keys with rotation;
* `database`: RDS PostgreSQL 16 Multi-AZ, KMS, PITR, deletion protection,
  `rds.force_ssl=1`;
* `secrets`: Secrets Manager;
* `storage`: EFS for patient files and the model cache, with TLS-only access
  through access points;
* `alb`: TLS 1.3/1.2 policy, ACM, 80 to 301, host-only rule, WAF;
* `cognito`: MFA required, OIDC client for the BFF;
* `ecs_cluster` and `ecs_service`: read-only, non-root, all capabilities
  dropped, secrets from Secrets Manager, circuit-breaker rollback;
* `scheduled_task`: hourly purge job with a dead-letter queue;
* `observability`: SNS, alarms, dashboard;
* `backup`: AWS Backup daily and weekly, with a copy to ap-south-2;
* `search`: OpenSearch, optional (see below).

**Unvalidated.** `terraform` was not available, so `terraform fmt`,
`validate` and `plan` have never run. Only a custom cross-reference check
ran (see the checklist). Expect the first `terraform validate` to find
errors.

1. **State:** create an S3 state bucket (versioned, SSE-KMS, access limited
   to the deploy role). Copy `backend.hcl.example` to `backend.hcl`, then run
   `terraform init -backend-config=backend.hcl`. State contains the generated
   owner and API database passwords and the signing keys.
2. **Variables:** copy `terraform.tfvars.example` to `terraform.tfvars`. The
   ECS module refuses images that are not pinned `@sha256`. `elasticsearch_url`
   and `qdrant_url` must point at a search tier this configuration does not
   create (see [Search tier](#search-tier)).
3. **First apply:** `terraform plan -out plan.tfplan`, review it, then
   `terraform apply plan.tfplan`. Without `route53_zone_id`, create the
   `certificate_validation_records` output records in DNS. Apply waits for
   ACM to issue the certificate.
4. **Operator secrets:** write `llm_api_key`, `elasticsearch_password`,
   `elasticsearch_ingestion_password`, `qdrant_query_key` and
   `qdrant_ingestion_key` with `aws secretsmanager put-secret-value`. ECS
   refuses to start a task whose secret has no value.
5. **Images:** push to the `ecr_repository_urls` output (tags are immutable,
   scan on push), pin the digests in `terraform.tfvars`, and apply again.
6. **Migrate, for every release, before the API rolls:** take a manual RDS
   snapshot first (`aws rds create-db-snapshot`). Then run:
   ```sh
   aws ecs run-task --cluster <ecs_cluster_name> --launch-type FARGATE \
     --task-definition <migrate_task_definition_arn> \
     --network-configuration 'awsvpcConfiguration={subnets=[...],securityGroups=[...],assignPublicIp=DISABLED}'
   aws ecs wait tasks-stopped --cluster <ecs_cluster_name> --tasks <task-arn>
   aws ecs describe-tasks ... --query 'tasks[0].containers[0].exitCode'   # must be 0
   ```
   The `migrate_network` output gives the subnets and security group.
7. **Roll the services:** apply with the new digests. The ECS circuit
   breaker rolls back a deployment whose tasks never become healthy.
8. **DNS:** point `domain_name` at `alb_dns_name`. Confirm the SNS email
   subscriptions.
9. **Verify:** run the same checks as target A. Then run a **restore drill
   on staging** (see [DISASTER_RECOVERY.md](DISASTER_RECOVERY.md)). That drill
   is the AUD-038 acceptance step that has not happened yet.

## Rollback

* **Application (compose):** set the previous digest in the env file, then
  `$C up -d api frontend maintenance`. On AWS, set the previous digest and
  apply, or let the circuit breaker roll back.
* **Schema:** treat migrations as roll-forward. If a release must be undone
  *after* its migration ran, prefer a fix-forward migration. If data must go
  back, restore the pre-release backup into a **new** database
  ([BACKUP_AND_RESTORE.md](BACKUP_AND_RESTORE.md)) and point both URLs at
  it. That is why a backup or snapshot is taken before every migrate.
  Alembic downgrades exist per revision but are **not tested** against real
  data. Do not use them on production without a rehearsal.
* **Infrastructure:** `terraform plan` against the previous commit. RDS,
  the ALB and the Cognito pool have deletion protection, so a destructive
  plan fails instead of deleting them.

## Search tier

The code uses the official `elasticsearch` 8.19 client against Elasticsearch
8.19.3, and `qdrant-client` 1.19 against Qdrant 1.19.1
(`backend/pyproject.toml`).

* **Amazon OpenSearch** (`modules/search`, `enable_opensearch`) is encrypted
  at rest and in transit, VPC-only, with fine-grained access control. It is
  **not usable by the current code**: the 8.x Elasticsearch client refuses
  non-Elasticsearch servers, and the reference architecture forbids a silent
  substitution. Using it means migrating to `opensearch-py` (code change,
  ADR, retrieval evaluation).
* **Elasticsearch 8.19 on AWS:** Elastic Cloud in ap-south-1, or a
  self-managed cluster on EC2 with encrypted EBS and TLS. Neither is in this
  Terraform.
* **Qdrant:** Qdrant's documentation states that network file systems such
  as NFS are not supported for its storage. **Running Qdrant on ECS with EFS
  is therefore not recommended** and is not provisioned. Options are Qdrant
  on ECS on EC2 with an EBS volume, or Qdrant Cloud (hybrid) after a
  data-terms review. The collection holds knowledge-corpus vectors only,
  never patient data. It can be rebuilt with `python -m app.rag.cli ingest`,
  which bounds its recovery need.

## What is still missing

These items are not done. Each one is also a status line in
[NFR_CHECKLIST.md](NFR_CHECKLIST.md).

1. **SSO/MFA is not integrated in the application.** The API still issues its
   own HS256 JWTs after email and password login
   (`backend/app/api/v1/endpoints/auth.py`, `backend/app/security/jwt.py`).
   It has local lockout and revocation, but no OIDC, no JWKS validation and
   no MFA. The Cognito pool (MFA `ON`, code flow) exists only as IaC. The BFF
   needs an OIDC callback route, and the API needs to accept Cognito-issued
   tokens and map groups to roles.
2. **No staging environment exists**, so the acceptance criterion "staging
   passes the NFR checklist and a restore drill" is **not met**.
3. **Search tier on AWS:** undecided and unprovisioned (see above).
4. **Usage controls are per host.** The API's traffic store is a local
   SQLite file (`enforcement_scope: single_host`). The API therefore runs as
   one task or container. More replicas need a shared store (code change).
5. **TLS from the API to PostgreSQL** is `sslmode=require` on AWS: encrypted,
   but the server certificate is not verified. `verify-full` needs the RDS
   CA bundle in the image (Dockerfile change). On compose, internal traffic
   is plain TCP on internal Docker networks.
6. **API egress** is open (it needs the LLM provider). No egress proxy or
   allow-list exists.
7. **Model seeding** for the offline model tier (step 5 above) is not
   automated or rehearsed. The `models` service itself has been validated with
   `docker compose config` only, not started in a container; the server and
   its client were exercised on the development machine (RAG_PERFORMANCE.md).
   `generate_compose_secrets.py` does not yet create `model_server_token`.
   The Terraform has no model-tier service.
8. **Proxy and Terraform** have never been executed (`nginx -t`,
   `terraform validate` and `plan` not run).
9. **Third-party images** other than PostgreSQL, Elasticsearch and Qdrant are
   pinned by tag only.
