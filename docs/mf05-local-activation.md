# MF-05 local activation — 3 November 2026

The existing MF-05 implementation is now enabled on the local development
instance. This records operational activation, not production certification or
live-model acceptance. No application source or dependency changes were needed.

## Configuration and startup

- Verified the development target is `127.0.0.1:5545/mediflow_recovery`.
  Application marker `5a1f8c3b7d29` and checkpoint version 9 match the installed
  schema histories. No pending checkpoint upgrade was needed.
- Backed up the original private `backend/.env` outside Git before editing it.
  Backup, process records and service logs are under the operator-only directory
  `C:/Users/USER/.codex/mediflow-mf05-activation-20261103/`.
- Generated a private stable random quota key without printing it. Enabled
  controls, selected an absolute local store path and kept trusted proxies empty.
  Unrelated environment settings were preserved. Live-evaluation flags are off.
- Restricted the private environment, runtime directory and backup directory
  ACLs to the current Windows operator and SYSTEM. Both environment and runtime
  files remain ignored by Git. Do not publish these files or rotate the key
  merely to clear quotas.
- Initialized the previously absent `backend/.runtime/traffic-control.sqlite3`
  once with `.venv/Scripts/python.exe -m app.usage_controls initialize`.
  `status` reported enabled with no provider leases. Existing stores were not
  replaced. The store uses rollback-journal mode `DELETE`.
- Started the API with the existing application lifespan using
  `.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
  --no-proxy-headers --no-access-log`. The lifespan retains its existing
  idempotent checkpoint setup; its version was already current. No migration
  command, schema repair, reset or synthetic-data generation was run.
- Started the frontend with `node node_modules/next/dist/bin/next dev
  --hostname 127.0.0.1 --port 3000`. Both services are local development
  processes, not an installed Windows service or production deployment.

## Verification

Evidence: `audit/2026-11-03/mf05-activation/`.

Actual HTTP smoke probes alternated between FastAPI and the Next.js login
proxy using a nonexistent probe account. The first ten attempts returned 401.
Attempts eleven and twelve returned 429 with a positive `Retry-After`,
`Cache-Control: no-store`, a safe error envelope and a correlation ID. Different
spoofed forwarding headers did not create independent buckets. Health and
readiness remained 200 while login was throttled. A separate process opened
the persistent quota file and observed the ten admitted attempts.

After the fixed minute window expired, the proxy login probe returned 401 again,
confirming ordinary authentication was available. No account was created.
Read-only fingerprints of all 27 public tables and their 25 existing rows matched
before and after the main throttle smoke. This is a local data check, not the
guarded integration acceptance suite or a full schema preservation assertion.
Provider call credits and lease counts remained zero. Readiness reported
`usage_controls=ready` and `enforcement_scope=single_host`.

The original damaged database and isolated acceptance container remain stopped.
Their storage was not used by this smoke. No regression suites were rerun for
configuration-only activation; earlier MF-05 and MF-25 evidence remains dated
implementation evidence. No browser UAT, deployment load test or paid provider
request was performed. An existing Starlette 413 constant deprecation warning
is still present and was not suppressed.

## Limits and next work

The store, key and policy must remain stable and shared by every API worker on
this host. Startup must retain `--no-proxy-headers`. Losing quota state or
restoring an old snapshot can weaken enforcement. Use SQLite's backup API or a
quiesced snapshot for future store backups, preserving any hot rollback journal.
Do not reinitialize an existing store.

Next.js logins share its socket-address bucket until a separately reviewed
trusted-edge integration exists. The current policy is conservative and can
throttle multiple users together. Multi-host deployment needs a different shared
enforcement backend. Provider call quotas and concurrency limits are active;
they are not a hard monetary spending ceiling. Provider-side financial controls
remain a separate operational requirement.

MF-06 live-model acceptance is the next recommended task. It requires explicit
authorization for paid calls and a bounded acceptance budget. It was not started.
