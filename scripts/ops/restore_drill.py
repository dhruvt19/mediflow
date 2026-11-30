"""Restore drill: prove the newest MediFlow backup restores and verifies (AUD-038).

The drill restores the newest complete backup (a ``*.dump`` with its
``*.manifest.json``, as written by ``deploy/compose/backup/backup.sh``) into a
brand-new, throwaway ``postgres:16-alpine`` container and checks that:

* the dump's SHA-256 and size match its manifest;
* ``pg_restore --list`` can read it, with the table-of-contents size recorded
  at backup time;
* ``alembic_version`` in the restored database equals the revision recorded at
  backup time and the repository's Alembic head(s);
* the exact row count of every table recorded at backup time matches;
* a patient-attachment archive named by the manifest has the recorded
  SHA-256, size and file count (`tar -tzf`).

It reports the elapsed time from start to a verified database (the database
part of the RTO) and the backup's age (the RPO if disaster struck now), and it
always removes its container and that container's anonymous volume.

Safety rules, enforced before anything is started:

* the host port must not be one of the protected ports 5543, 5544 or 5545
  (or any port given with ``--protect-port``), must be a loopback-only binding,
  and must be free;
* the container name must not exist yet - an existing container (and so an
  existing database) is never reused or restored into;
* the restore database is created by the drill and must not already exist.

Nothing here prints a credential: the throwaway superuser password is
generated, passed to Docker through the environment only, and discarded.

    python scripts/ops/restore_drill.py --backup-dir /srv/mediflow/backups/dumps \
        --log docs/operations/restore-drill-2026-11-27.log

Exit status: 0 drill passed, 1 verification failed, 2 refused for safety,
3 the drill could not run.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TextIO

PROTECTED_PORTS: frozenset[int] = frozenset({5543, 5544, 5545})
DEFAULT_IMAGE = "postgres:16-alpine"
DEFAULT_CONTAINER_PREFIX = "mediflow-aud038-drill"
DEFAULT_RUN_AS = "70:70"  # the postgres user of the alpine image
DEFAULT_RTO_TARGET_SECONDS = 4 * 3600
RESTORE_DATABASE = "mediflow_restore_drill"
DRILL_SUPERUSER = "drill"
CONTAINER_BACKUP_DIR = "/backup"
REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ALEMBIC_VERSIONS = REPOSITORY_ROOT / "backend" / "alembic" / "versions"

_NAME = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,62}$")
_TABLE = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")
_DUMP_FILE = re.compile(r"^[A-Za-z0-9_.-]+\.dump$")
_FILES_ARCHIVE = re.compile(r"^[A-Za-z0-9_.-]+\.files\.tar\.gz$")
_REVISION = re.compile(r"^revision\s*(?::[^=]+)?=\s*['\"]([0-9A-Za-z_]+)['\"]", re.MULTILINE)
_DOWN_REVISION = re.compile(r"^down_revision\s*(?::[^=]+)?=\s*(.+)$", re.MULTILINE)
_QUOTED = re.compile(r"['\"]([0-9A-Za-z_]+)['\"]")

EXIT_PASSED, EXIT_FAILED, EXIT_REFUSED, EXIT_ERROR = 0, 1, 2, 3


class DrillRefusedError(RuntimeError):
    """A safety rule forbids running the drill as requested."""


class DrillError(RuntimeError):
    """The drill could not run (Docker, backup or container problem)."""


# --------------------------------------------------------------------------- #
# Inputs                                                                      #
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class BackupSet:
    """One complete backup: a custom-format dump and its manifest."""

    dump: Path
    manifest_path: Path
    manifest: dict[str, object]

    @classmethod
    def newest(cls, directory: Path) -> BackupSet:
        """The most recent backup whose manifest and dump both exist."""

        if not directory.is_dir():
            raise DrillError(f"Backup directory {directory.name!r} does not exist.")
        candidates: list[tuple[str, BackupSet]] = []
        for manifest_path in directory.glob("*.manifest.json"):
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            dump_name = str(manifest.get("dump_file", ""))
            if not _DUMP_FILE.fullmatch(dump_name):
                continue
            dump = directory / dump_name
            if dump.is_file():
                finished = str(manifest.get("finished_at", ""))
                candidates.append((finished, cls(dump, manifest_path, manifest)))
        if not candidates:
            raise DrillError("No complete backup (dump plus manifest) was found.")
        return max(candidates, key=lambda item: (item[0], item[1].dump.name))[1]

    @property
    def source(self) -> dict[str, object]:
        source = self.manifest.get("source")
        if not isinstance(source, dict):
            raise DrillError("The manifest has no 'source' section.")
        return source

    @property
    def recorded_counts(self) -> dict[str, int]:
        counts = self.source.get("table_row_counts")
        if not isinstance(counts, dict) or not counts:
            raise DrillError("The manifest records no table row counts.")
        result: dict[str, int] = {}
        for table, count in counts.items():
            if not _TABLE.fullmatch(str(table)) or not isinstance(count, int):
                raise DrillError("The manifest holds a malformed table row count.")
            result[str(table)] = count
        return result

    @property
    def recorded_revisions(self) -> frozenset[str]:
        revisions = self.source.get("alembic_version")
        if not isinstance(revisions, list):
            raise DrillError("The manifest records no Alembic revision list.")
        return frozenset(str(item) for item in revisions)

    @property
    def finished_at(self) -> datetime | None:
        raw = str(self.manifest.get("finished_at", ""))
        try:
            return datetime.strptime(raw, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
        except ValueError:
            return None

    @property
    def files_archive(self) -> Path | None:
        """The patient-attachment archive the manifest names, if any."""

        name = self.manifest.get("files_archive")
        if name is None:
            return None
        if not isinstance(name, str) or not _FILES_ARCHIVE.fullmatch(name):
            raise DrillError("The manifest names a malformed files archive.")
        return self.dump.parent / name

    def actual_digest(self) -> tuple[str, int]:
        return file_digest(self.dump)


def file_digest(path: Path) -> tuple[str, int]:
    """SHA-256 and size of a file, read in 1 MiB blocks."""

    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
            size += len(block)
    return digest.hexdigest(), size


class AlembicHeads:
    """Repository Alembic head(s), read from the version files without importing them."""

    @staticmethod
    def from_versions_dir(directory: Path) -> frozenset[str]:
        if not directory.is_dir():
            raise DrillError("The Alembic versions directory does not exist.")
        revisions: set[str] = set()
        parents: set[str] = set()
        for path in directory.glob("*.py"):
            text = path.read_text(encoding="utf-8")
            revision = _REVISION.search(text)
            if revision is None:
                continue
            revisions.add(revision.group(1))
            down = _DOWN_REVISION.search(text)
            if down is not None:
                parents.update(_QUOTED.findall(down.group(1)))
        heads = frozenset(revisions - parents)
        if not heads:
            raise DrillError("No Alembic head could be determined.")
        return heads


# --------------------------------------------------------------------------- #
# Docker                                                                      #
# --------------------------------------------------------------------------- #


class DockerCli:
    """Thin wrapper over the docker CLI. Arguments never contain secrets."""

    def __init__(self, executable: str = "docker") -> None:
        self._executable = executable

    def run(
        self,
        args: Sequence[str],
        *,
        stdin: str | None = None,
        extra_env: dict[str, str] | None = None,
        timeout: float = 600.0,
        check: bool = True,
    ) -> subprocess.CompletedProcess[str]:
        env = {**os.environ, **(extra_env or {})}
        try:
            completed = subprocess.run(  # noqa: S603 - fixed executable, list arguments
                [self._executable, *args],
                input=stdin,
                capture_output=True,
                text=True,
                env=env,
                timeout=timeout,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise DrillError(f"docker {args[0]} could not run: {type(exc).__name__}") from None
        if check and completed.returncode != 0:
            detail = (completed.stderr or completed.stdout).strip().splitlines()[-1:] or [""]
            raise DrillError(f"docker {args[0]} failed: {detail[0][:300]}")
        return completed

    def container_exists(self, name: str) -> bool:
        result = self.run(
            ["ps", "-a", "--filter", f"name=^/{name}$", "--format", "{{.Names}}"], check=False
        )
        return name in result.stdout.split()


# --------------------------------------------------------------------------- #
# Throwaway PostgreSQL                                                        #
# --------------------------------------------------------------------------- #


class PortGuard:
    """Choose or validate the loopback host port of the throwaway container."""

    def __init__(self, protected: frozenset[int]) -> None:
        self._protected = protected

    def validate(self, port: int) -> int:
        if port in self._protected:
            raise DrillRefusedError(f"Port {port} is protected; the drill never uses it.")
        if not 1024 < port < 65536:
            raise DrillRefusedError("The drill port must be between 1025 and 65535.")
        if not self._is_free(port):
            raise DrillRefusedError(f"Port {port} is already in use on 127.0.0.1.")
        return port

    def choose(self) -> int:
        for _ in range(50):
            port = 20000 + secrets.randbelow(40000)
            if port not in self._protected and self._is_free(port):
                return port
        raise DrillError("No free loopback port was found.")

    @staticmethod
    def _is_free(port: int) -> bool:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            try:
                probe.bind(("127.0.0.1", port))
            except OSError:
                return False
        return True


@dataclass(slots=True)
class ThrowawayPostgres:
    """A brand-new PostgreSQL container, removed with its volume on exit."""

    docker: DockerCli
    image: str
    name: str
    port: int
    backup_dir: Path
    run_as: str
    removed: bool = field(default=False, init=False)
    #: True only once this drill has established that the name was free, so a
    #: container that existed before the drill is never removed by it.
    owned: bool = field(default=False, init=False)

    def start(self) -> None:
        if self.docker.container_exists(self.name):
            raise DrillRefusedError(f"Container {self.name} already exists; it is never reused.")
        self.owned = True
        password = secrets.token_urlsafe(32)
        self.docker.run(
            [
                "run",
                "--detach",
                "--name",
                self.name,
                "--label",
                "com.mediflow.purpose=restore-drill",
                "--user",
                self.run_as,
                "--cap-drop",
                "ALL",
                "--security-opt",
                "no-new-privileges:true",
                "--publish",
                f"127.0.0.1:{self.port}:5432",
                "--env",
                "POSTGRES_PASSWORD",  # value comes from the environment below
                "--env",
                f"POSTGRES_USER={DRILL_SUPERUSER}",
                "--env",
                "POSTGRES_DB=postgres",
                "--volume",
                f"{self.backup_dir.resolve()}:{CONTAINER_BACKUP_DIR}:ro",
                self.image,
            ],
            extra_env={"POSTGRES_PASSWORD": password},
            timeout=120,
        )
        del password

    def wait_ready(self, timeout: float = 180.0) -> None:
        # TCP inside the container: the entrypoint's temporary init server
        # listens on the Unix socket only, so this succeeds only once the
        # real server is up.
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            probe = self.docker.run(
                ["exec", self.name, "pg_isready", "-h", "127.0.0.1", "-U", DRILL_SUPERUSER],
                check=False,
                timeout=30,
            )
            if probe.returncode == 0:
                return
            time.sleep(1.0)
        raise DrillError("The throwaway PostgreSQL did not become ready in time.")

    def exec(self, args: Sequence[str], *, stdin: str | None = None) -> str:
        return self.docker.run(["exec", "-i", self.name, *args], stdin=stdin).stdout

    def psql(self, sql: str, *, database: str = "postgres") -> str:
        return self.exec(
            [
                "psql",
                "-X",
                "-q",
                "-At",
                "-v",
                "ON_ERROR_STOP=1",
                "-U",
                DRILL_SUPERUSER,
                "-d",
                database,
                "-f",
                "-",
            ],
            stdin=sql,
        ).strip()

    def remove(self) -> None:
        if not self.owned:
            return
        self.docker.run(["rm", "--force", "--volumes", self.name], check=False, timeout=120)
        self.removed = not self.docker.container_exists(self.name)


@contextmanager
def throwaway_postgres(container: ThrowawayPostgres) -> Iterator[ThrowawayPostgres]:
    try:
        container.start()
        yield container
    finally:
        container.remove()


# --------------------------------------------------------------------------- #
# The drill                                                                   #
# --------------------------------------------------------------------------- #


@dataclass(slots=True)
class Check:
    name: str
    passed: bool
    detail: str


@dataclass(slots=True)
class DrillReport:
    started_at: datetime
    backup_file: str
    container: str
    port: int
    image: str
    checks: list[Check] = field(default_factory=list)
    phases: dict[str, float] = field(default_factory=dict)
    rto_seconds: float | None = None
    rto_target_seconds: int = DEFAULT_RTO_TARGET_SECONDS
    backup_age_seconds: float | None = None
    container_created: bool = False
    container_removed: bool = False
    error: str | None = None

    @property
    def container_cleaned_up(self) -> bool:
        return self.container_removed or not self.container_created

    def add(self, name: str, passed: bool, detail: str) -> bool:
        self.checks.append(Check(name, passed, detail))
        return passed

    @property
    def passed(self) -> bool:
        return (
            self.error is None
            and bool(self.checks)
            and all(check.passed for check in self.checks)
            and self.rto_seconds is not None
            and self.rto_seconds <= self.rto_target_seconds
            and self.container_cleaned_up
        )

    def lines(self) -> list[str]:
        out = [
            f"MediFlow restore drill  started {self.started_at:%Y-%m-%dT%H:%M:%SZ}",
            f"backup        {self.backup_file}",
            f"target        throwaway container {self.container} "
            f"({self.image}, 127.0.0.1:{self.port}, database {RESTORE_DATABASE})",
        ]
        if self.backup_age_seconds is not None:
            out.append(
                f"backup age    {self.backup_age_seconds:.0f} s "
                f"(data loss if the primary were lost now)"
            )
        out.append("phases (s)    " + ", ".join(f"{k} {v:.2f}" for k, v in self.phases.items()))
        out.extend(
            f"[{'PASS' if check.passed else 'FAIL'}] {check.name}: {check.detail}"
            for check in self.checks
        )
        if self.rto_seconds is not None:
            verdict = "PASS" if self.rto_seconds <= self.rto_target_seconds else "FAIL"
            out.append(
                f"[{verdict}] RTO (database restore, start to verified): "
                f"{self.rto_seconds:.2f} s (target {self.rto_target_seconds} s)"
            )
        if self.error:
            out.append(f"[FAIL] drill error: {self.error}")
        if not self.container_created:
            out.append("[PASS] throwaway container: never created")
        else:
            out.append(
                f"[{'PASS' if self.container_removed else 'FAIL'}] throwaway container removed: "
                f"{'yes' if self.container_removed else 'NO - remove it by hand'}"
            )
        out.append(f"RESULT: {'PASS' if self.passed else 'FAIL'}")
        return out

    def summary(self) -> dict[str, object]:
        return {
            "event": "restore_drill.finished",
            "result": "pass" if self.passed else "fail",
            "backup_file": self.backup_file,
            "container": self.container,
            "rto_seconds": None if self.rto_seconds is None else round(self.rto_seconds, 2),
            "rto_target_seconds": self.rto_target_seconds,
            "backup_age_seconds": (
                None if self.backup_age_seconds is None else round(self.backup_age_seconds)
            ),
            "phases_seconds": {key: round(value, 2) for key, value in self.phases.items()},
            "checks": {check.name: check.passed for check in self.checks},
            "container_created": self.container_created,
            "container_removed": self.container_removed,
            "error": self.error,
        }


_COUNT_SQL = """
SELECT coalesce(json_object_agg(t.table_name, t.row_count ORDER BY t.table_name), '{}'::json)
  FROM (
    SELECT c.relname AS table_name,
           (xpath('/row/n/text()',
                  query_to_xml(format('SELECT count(*) AS n FROM %I.%I', n.nspname, c.relname),
                               false, true, '')))[1]::text::bigint AS row_count
      FROM pg_class c
      JOIN pg_namespace n ON n.oid = c.relnamespace
     WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')
  ) AS t;
"""


class RestoreDrill:
    """Runs one drill and fills a :class:`DrillReport`."""

    def __init__(
        self,
        backup: BackupSet,
        container: ThrowawayPostgres,
        expected_heads: frozenset[str],
        rto_target_seconds: int,
    ) -> None:
        self._backup = backup
        self._container = container
        self._expected_heads = expected_heads
        self._started = time.monotonic()
        self._mark = self._started
        self.report = DrillReport(
            started_at=datetime.now(UTC),
            backup_file=backup.dump.name,
            container=container.name,
            port=container.port,
            image=container.image,
            rto_target_seconds=rto_target_seconds,
        )
        finished = backup.finished_at
        if finished is not None:
            self.report.backup_age_seconds = (self.report.started_at - finished).total_seconds()

    def _phase(self, name: str) -> None:
        now = time.monotonic()
        self.report.phases[name] = now - self._mark
        self._mark = now

    def run(self) -> DrillReport:
        try:
            self._verify_checksum()
            with throwaway_postgres(self._container) as postgres:
                self._phase("container_start")
                postgres.wait_ready()
                self._phase("server_ready")
                self._verify_toc(postgres)
                self._verify_files_archive(postgres)
                self._create_database(postgres)
                self._restore(postgres)
                self._verify_restored(postgres)
                self.report.rto_seconds = time.monotonic() - self._started
        except DrillRefusedError:
            raise
        except (DrillError, ValueError, KeyError, TypeError) as exc:
            self.report.error = str(exc) if isinstance(exc, DrillError) else type(exc).__name__
        finally:
            self.report.container_created = self._container.owned
            self.report.container_removed = self._container.removed
        return self.report

    def _verify_checksum(self) -> None:
        digest, size = self._backup.actual_digest()
        recorded_digest = str(self._backup.manifest.get("sha256", ""))
        recorded_size = self._backup.manifest.get("dump_bytes")
        self.report.add(
            "dump checksum matches manifest",
            digest == recorded_digest and size == recorded_size,
            f"sha256 {digest[:16]}..., {size} bytes (manifest {recorded_size} bytes)",
        )
        self._phase("checksum")
        if digest != recorded_digest or size != recorded_size:
            raise DrillError("The dump does not match its manifest; it was not restored.")

    def _verify_toc(self, postgres: ThrowawayPostgres) -> None:
        listing = postgres.exec(["pg_restore", "--list", self._in_container(self._backup.dump)])
        entries = sum(1 for line in listing.splitlines() if line and not line.startswith(";"))
        recorded = self._backup.manifest.get("toc_entries")
        self.report.add(
            "pg_restore --list readable",
            entries > 0 and entries == recorded,
            f"{entries} TOC entries (manifest {recorded})",
        )
        self._phase("toc_list")

    def _verify_files_archive(self, postgres: ThrowawayPostgres) -> None:
        """Checksum and list the patient-attachment archive, when there is one."""

        archive = self._backup.files_archive
        if archive is None:
            note = str(self._backup.manifest.get("files_note", "no files archive in this backup"))
            self.report.add("patient files archive", True, f"not applicable: {note}")
            return
        if not archive.is_file():
            self.report.add("patient files archive", False, f"{archive.name} is missing")
            return
        digest, size = file_digest(archive)
        listing = postgres.exec(["tar", "-tzf", self._in_container(archive)])
        files = sum(1 for line in listing.splitlines() if line and not line.endswith("/"))
        manifest = self._backup.manifest
        passed = (
            digest == manifest.get("files_archive_sha256")
            and size == manifest.get("files_archive_bytes")
            and files == manifest.get("files_count")
        )
        self.report.add(
            "patient files archive checksum and listing",
            passed,
            f"{archive.name}: {size} bytes, {files} files "
            f"(manifest {manifest.get('files_archive_bytes')} bytes, "
            f"{manifest.get('files_count')} files), sha256 "
            f"{'matches' if digest == manifest.get('files_archive_sha256') else 'DIFFERS'}",
        )
        self._phase("files_archive")

    def _create_database(self, postgres: ThrowawayPostgres) -> None:
        exists = postgres.psql(
            # RESTORE_DATABASE is a module constant, never user input.
            f"SELECT count(*) FROM pg_database WHERE datname = '{RESTORE_DATABASE}';"  # noqa: S608
        )
        if exists != "0":
            raise DrillRefusedError(
                "The restore database already exists; the drill never reuses one."
            )
        postgres.psql(f'CREATE DATABASE "{RESTORE_DATABASE}";')
        self._phase("create_database")

    def _restore(self, postgres: ThrowawayPostgres) -> None:
        # Roles are cluster objects and are not in a pg_dump, so ownership and
        # grants are skipped here; production re-runs app.db.provision_roles
        # after a restore (docs/operations/BACKUP_AND_RESTORE.md).
        postgres.exec(
            [
                "pg_restore",
                "--exit-on-error",
                "--single-transaction",
                "--no-owner",
                "--no-privileges",
                "-U",
                DRILL_SUPERUSER,
                "-d",
                RESTORE_DATABASE,
                self._in_container(self._backup.dump),
            ]
        )
        self._phase("restore")
        self.report.add("pg_restore completed", True, "single transaction, exit-on-error")

    def _verify_restored(self, postgres: ThrowawayPostgres) -> None:
        revisions = frozenset(
            line
            for line in postgres.psql(
                "SELECT version_num FROM alembic_version ORDER BY 1;", database=RESTORE_DATABASE
            ).splitlines()
            if line
        )
        recorded = self._backup.recorded_revisions
        self.report.add(
            "alembic_version matches manifest and repository head",
            revisions == recorded == self._expected_heads,
            f"restored {sorted(revisions)}, manifest {sorted(recorded)}, "
            f"repository head {sorted(self._expected_heads)}",
        )

        restored = json.loads(postgres.psql(_COUNT_SQL, database=RESTORE_DATABASE) or "{}")
        expected = self._backup.recorded_counts
        missing = sorted(set(expected) - set(restored))
        mismatched = sorted(
            table for table in expected if table in restored and restored[table] != expected[table]
        )
        total = sum(expected.values())
        detail = f"{len(expected)} tables, {total} rows recorded at backup time"
        if missing:
            detail += f"; missing tables {missing}"
        if mismatched:
            detail += "; mismatched " + ", ".join(
                f"{table} {restored[table]} != {expected[table]}" for table in mismatched
            )
        if not missing and not mismatched:
            detail += "; every count matches"
        self.report.add(
            "row counts match backup-time counts", not missing and not mismatched, detail
        )
        self._phase("verify")

    @staticmethod
    def _in_container(path: Path) -> str:
        return f"{CONTAINER_BACKUP_DIR}/{path.name}"


# --------------------------------------------------------------------------- #
# CLI                                                                         #
# --------------------------------------------------------------------------- #


class Tee:
    """Write report lines to stdout and, optionally, a log file."""

    def __init__(self, log: TextIO | None) -> None:
        self._log = log

    def line(self, text: str) -> None:
        print(text)
        if self._log is not None:
            self._log.write(text + "\n")


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", maxsplit=1)[0])
    parser.add_argument("--backup-dir", type=Path, required=True, help="directory with dumps")
    parser.add_argument("--image", default=DEFAULT_IMAGE)
    parser.add_argument("--port", type=int, help="loopback host port (default: random free)")
    parser.add_argument("--protect-port", type=int, action="append", default=[])
    parser.add_argument("--container-prefix", default=DEFAULT_CONTAINER_PREFIX)
    parser.add_argument("--run-as", default=DEFAULT_RUN_AS, help="uid:gid inside the container")
    parser.add_argument("--alembic-versions", type=Path, default=DEFAULT_ALEMBIC_VERSIONS)
    parser.add_argument(
        "--expected-head",
        action="append",
        help="expected Alembic head (default: computed from --alembic-versions)",
    )
    parser.add_argument("--rto-target-seconds", type=int, default=DEFAULT_RTO_TARGET_SECONDS)
    parser.add_argument("--log", type=Path, help="also write the report to this file")
    return parser.parse_args(argv)


def build_container_name(prefix: str) -> str:
    stamp = datetime.now(UTC).strftime("%Y%m%dt%H%M%S")
    name = f"{prefix}-{stamp}-{secrets.token_hex(3)}"
    if not _NAME.fullmatch(name):
        raise DrillRefusedError(
            "The container prefix must be lower-case letters, digits, '.', '_' or '-'."
        )
    return name


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    log_handle = args.log.open("w", encoding="utf-8", newline="\n") if args.log else None
    try:
        return run_drill(args, Tee(log_handle))
    finally:
        if log_handle is not None:
            log_handle.close()


def run_drill(args: argparse.Namespace, out: Tee) -> int:
    protected = PROTECTED_PORTS | frozenset(args.protect_port)
    container: ThrowawayPostgres | None = None
    try:
        if not re.fullmatch(r"\d{1,5}:\d{1,5}", args.run_as):
            raise DrillRefusedError("--run-as must be uid:gid.")
        guard = PortGuard(protected)
        port = guard.validate(args.port) if args.port is not None else guard.choose()
        backup = BackupSet.newest(args.backup_dir)
        heads = (
            frozenset(args.expected_head)
            if args.expected_head
            else AlembicHeads.from_versions_dir(args.alembic_versions)
        )
        container = ThrowawayPostgres(
            docker=DockerCli(),
            image=args.image,
            name=build_container_name(args.container_prefix),
            port=port,
            backup_dir=args.backup_dir,
            run_as=args.run_as,
        )
        report = RestoreDrill(backup, container, heads, args.rto_target_seconds).run()
    except DrillRefusedError as exc:
        out.line(f"REFUSED: {exc}")
        if container is not None and container.owned:
            out.line(f"throwaway container removed: {'yes' if container.removed else 'NO'}")
        return EXIT_REFUSED
    except DrillError as exc:
        out.line(f"ERROR: {exc}")
        return EXIT_ERROR
    for text in report.lines():
        out.line(text)
    out.line(json.dumps(report.summary(), sort_keys=True))
    return EXIT_PASSED if report.passed else EXIT_FAILED


if __name__ == "__main__":
    sys.exit(main())
