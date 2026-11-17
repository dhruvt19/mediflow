# MF-04 PostgreSQL fault verification

These tests own a separate disposable PostgreSQL 16 container and volume on
`127.0.0.1:5558/mediflow_mf04_faults`. They never use ports 5543 or 5545,
load the legacy pytest conftest, or edit `.env` / `.env.test`. Normal migrations
and checkpoint setup are permitted only on this new, explicitly owned target.

First setup, from `backend`:

```powershell
.venv\Scripts\python.exe -m workflow_recovery_tests.run
```

The setup refuses existing destinations. Re-run against the labelled existing
fault-test database without resetting or deleting anything:

```powershell
docker start mediflow-mf04-faults-20261102
.venv\Scripts\python.exe -m workflow_recovery_tests.check
```

The second command loads its private connection configuration from
`%USERPROFILE%\.codex\mediflow-mf04-faults-20261102\test.env`, checks the target
and container label, and runs with `--noconftest -p no:cacheprovider`. Test data
uses unique identifiers and is retained, including immutable audit/revision
records. Teardown closes connections; it does not drop tables or bypass triggers.

The real HTTP handlers, bearer-token authentication, SQL repositories, advisory
locks, PostgresSaver and LangGraph execute. Agent outputs are deterministic and
no provider client is constructed. Faults include actual SQL division errors,
termination of the request's PostgreSQL connection, and simulated loss of an
acknowledgement after a real successful commit. Separate connections check
visibility; a separate Python process verifies restart recovery. The historical
negative control deliberately uses the former unbound saver to reproduce its
split, then verifies serialized document reconciliation.

JUnit output is `audit/2026-11-02/evidence/mf04-postgres.xml`. This suite is not
the protected Phase-12 suite, browser automation, a live-provider test or a full
application regression. Stop the test container after verification; retain the
volume for evidence. Never redirect this runner to another database.
