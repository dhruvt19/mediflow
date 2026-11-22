# Proposed Docker recovery maintenance — awaiting specific owner approval

The Stage 2 baseline preserves all 917 Git-visible files, complete dirty/staged diffs, a Git bundle and private raw configurations for 35 existing containers. Source changes are on codex/stage-2-engineering-gates. This plan concerns runtime recovery only, not repository publication or branch policy changes.

## Observed fault and bounded actions already taken

Docker API calls return HTTP 500 or time out across API versions 1.56, 1.55, 1.53 and 1.47. Docker Desktop status times out. WSL lists docker-desktop as Running, but a read-only /proc/meminfo command fails with Wsl/Service/0x8007274c. The two newly started Stage 2 builds were cancelled by their exact client process identities; no existing service/container was stopped or replaced by that cancellation. Actual clean-build and image-scan success has not been claimed.

Read-only diagnostics: audit/stage-2/docker-api-diagnostics.json; audit/stage-2/docker-vm-memory.txt; audit/stage-2/cancelled-owned-build-clients.json. Raw local logs remain ignored. Source work and provider-free native tests can continue independently.

## Scope requiring approval

Restart Docker Desktop to recover its unresponsive WSL engine. This interrupts Docker workloads, including protected mediflow-phase12-test-pg on 127.0.0.1:5543 (container 09b1cf95179a0d093c9971017810dc239bf17becd96027f81994938d6c26773d) and other previously running Docker services. Section 3.2 of the user's Stage 2 prompt explicitly protects port 5543 and shared infrastructure; general code-editing authorization is not treated as this maintenance exception.

Attempt the normal Docker Desktop restart first. If its control plane remains unresponsive, terminate only the named docker-desktop WSL distribution and relaunch the existing Docker Desktop application in the background. Never unregister a distribution, delete/move a VHD, reset Docker Desktop, delete volumes, prune images/volumes, reset a database, change credentials or run migrations on protected services. Native Windows PostgreSQL is outside this recovery and must not be restarted or reconfigured.

## Preservation and recovery limits

Existing named volumes, container definitions, credentials and original quota configuration/reservations must be retained. Tested Stage 1 backups exist for its maintained services and actual configured database 5545. This does not establish a new backup or restore test for protected 5543. A fresh backup through the unresponsive Docker engine is unavailable; this limitation is part of the approval decision. The operation is an engine restart followed by existing-service recovery, not a data restore or schema operation.

## Verification and stop conditions

After the engine responds, compare every pre-existing container ID, image ID, host binding and persistent volume mapping with the private baseline. Recover only containers that were running before the fault, using their existing IDs; leave preserved/stopped containers stopped. Verify protected 5543's original ID/image/binding/mount without migrations or fixture execution. Verify actual application DB 5545, search/vector/Sonar authentication and scoped access. Confirm the original three uncertain provider reservations remain retained; no reconciliation, credit refund, replacement quota namespace or limit change is authorized.

If an original volume or identity is missing/mismatched, stop and preserve diagnostic evidence. Do not initialize replacement data. Retry Stage 2 clean builds sequentially with bounded resource use only after runtime health is restored. Retain original failed/cancelled attempts as failed execution evidence.

Approval of this plan authorizes only the described restart/interruption and recovery of original running containers. Production deployment, clinical use, repository publication and branch-protection mutation remain separate decisions.
