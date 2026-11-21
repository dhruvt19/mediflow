> HISTORICAL INITIAL ASSESSMENT: superseded by the current Stage 1 release gate after additional runtime evidence.

# Stage 1 infrastructure inventory

19 November 2026. Source-of-truth: [initial actual runtime](../runtime-inventory.json), [effective current containers](../current-runtime.json), [Windows listeners](../effective-host-bindings.json), [network-context tests](../network-context-verification.json). Nineteen containers were inventoried initially, including running and stopped services. Sole project owner in this chat owns the personal laptop/project; Codex performs approved operations. Image IDs, Compose ownership, host bindings, named persistence, health and restart policies are retained without environment values. A volume label is not proof of its data's clinical provenance.

## Before and after

- Elasticsearch 8.19.3: wildcard host 9200, security disabled, anonymous 200 before. Now 127.0.0.1:9200, security enabled, anonymous/invalid 401; scoped application data access succeeds. Original named search volume retained; former container stopped and preserved.
- Qdrant 1.19.1: wildcard 6333/6334, no configured key, anonymous collections 200 before. Now loopback only, server key/JWT RBAC enabled; anonymous/invalid 401; exact configured collection query access succeeds and unrelated access is denied. Original vector volume retained.
- Named Docker main PostgreSQL: wildcard 5432 before; now private Docker network only. Native Windows PostgreSQL 17 already owns host 5432, so the failed loopback replacement was retired without deleting volumes. Native process was not stopped or reconfigured.
- Legacy Docker postgres-app 5434 and test-pg 5433: wildcard before, loopback-only now, same data volumes/cluster identities and authenticated client connections. Invalid passwords denied. These names do not identify the actual configured application database.
- Actual application DB: [configured DATABASE_URL metadata](../actual-application-database.json) resolves to 127.0.0.1:5545/mediflow_recovery. This pre-existing loopback service was not restarted or reconfigured. Dataset was natively backed up/restored into an owned copy. Protected 5543 also unchanged and not restarted.
- SonarQube 9000: wildcard and forced auth false before; loopback and forced auth true now. Anonymous projects/users APIs return 401; public system-status 200 is an intentional liveness surface. Existing password was not reset; default admin credentials were invalid. No owner operator credential was available to this run.

## Boundaries and remaining exposure

Authorized and unauthorized probes ran locally and from an independent Docker-bridge context through host.docker.internal: Elasticsearch, Qdrant and Sonar protected APIs returned 401 remotely from that context. Windows firewall profiles were enabled; no firewall rules changed. This is not an Internet/LAN penetration test. The separate native Windows PG 5432 still listens on 0.0.0.0/::; one invalid-password probe confirmed password authentication, but its ownership/client/network-maintenance boundary requires a separate decision. All unrelated/legacy containers remained untouched. No patient-content query was published.
