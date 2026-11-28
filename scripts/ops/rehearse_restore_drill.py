"""Local end-to-end backup-and-restore rehearsal (AUD-038).

Builds everything it needs from scratch and removes all of it afterwards:

1. a throwaway source PostgreSQL 16 container, hardened like the production
   ``db`` service (non-root uid 70, read-only root filesystem, all
   capabilities dropped, no-new-privileges), on a random loopback port;
2. the real deploy steps against it: Alembic ``upgrade head``,
   ``app.db.setup_checkpoints``, ``app.db.provision_roles`` and
   ``deploy/compose/bin/provision_backup_role.py``;
3. a few synthetic rows written through the least-privilege API login, plus
   privilege checks (the backup login cannot write, the API login cannot DDL);
4. three runs of the real ``deploy/compose/backup/backup.sh --once`` in a
   separate hardened container, into a named volume laid out exactly like the
   production ``backups`` volume, with a retention check and ``--check``;
5. ``scripts/ops/restore_drill.py`` against the newest backup, then two
   negative drills (a protected port and a tampered dump) that must fail.

Every container and volume is named ``mediflow-aud038-rehearsal-<id>...`` and
is removed in a ``finally`` block. Generated passwords live only in memory and
in a temporary work directory outside the repository that is deleted at the
end; they are redacted from everything this script prints or logs.

Backend steps run with the backend virtualenv's Python from inside the work
directory, so no ``backend/.env`` is ever loaded.

    python scripts/ops/rehearse_restore_drill.py \
        --log docs/operations/restore-drill-2026-11-27.log
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from restore_drill import PROTECTED_PORTS, DockerCli, DrillError, PortGuard

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
BACKEND = REPOSITORY_ROOT / "backend"
BACKUP_SCRIPT_DIR = REPOSITORY_ROOT / "deploy" / "compose" / "backup"
BACKUP_ROLE_SCRIPT = REPOSITORY_ROOT / "deploy" / "compose" / "bin" / "provision_backup_role.py"
DRILL_SCRIPT = Path(__file__).resolve().parent / "restore_drill.py"
PREFIX = "mediflow-aud038-rehearsal"
IMAGE = "postgres:16-alpine"
DATABASE = "mediflow"
OWNER, APP_ROLE, BACKUP_ROLE = "mediflow_owner", "mediflow_app", "mediflow_backup"
HARDENING = [
    "--user", "70:70",
    "--read-only",
    "--cap-drop", "ALL",
    "--security-opt", "no-new-privileges:true",
    "--tmpfs", "/tmp",  # noqa: S108 - a container tmpfs, not a host path
]  # fmt: skip

SEED_SQL = """
BEGIN;
INSERT INTO users (id, email, password_hash, full_name, role, is_active)
VALUES ('00000000-0000-4000-8000-000000000001', 'drill.admin@example.invalid',
        '!synthetic-not-a-password-hash', 'Drill Administrator', 'admin', true),
       ('00000000-0000-4000-8000-000000000002', 'drill.doctor@example.invalid',
        '!synthetic-not-a-password-hash', 'Drill Doctor', 'doctor', true);
INSERT INTO patients (id, first_name, last_name, date_of_birth, sex, phone_number, created_by_id)
VALUES ('00000000-0000-4000-8000-000000000101', 'Synthetic', 'Patient-One', '1980-01-01',
        'female', '+910000000001', '00000000-0000-4000-8000-000000000002'),
       ('00000000-0000-4000-8000-000000000102', 'Synthetic', 'Patient-Two', '1975-06-15',
        'male', '+910000000002', '00000000-0000-4000-8000-000000000002'),
       ('00000000-0000-4000-8000-000000000103', 'Synthetic', 'Patient-Three', '1990-12-31',
        'other', '+910000000003', '00000000-0000-4000-8000-000000000001');
COMMIT;
SELECT 'users=' || count(*) FROM users;
SELECT 'patients=' || count(*) FROM patients;
"""


SEED_FILES_SCRIPT = r"""
set -e
d=/srv/api-data/patient-files/00000000-0000-4000-8000-000000000101
mkdir -p "$d"
printf 'synthetic attachment one\n' > "$d/one.txt"
printf 'synthetic attachment two\n' > "$d/two.txt"
"""


class RehearsalError(RuntimeError):
    """A rehearsal step did not produce the expected result."""


class Redactor:
    """Removes every generated secret from text before it is shown or logged."""

    def __init__(self) -> None:
        self._secrets: list[str] = []

    def add(self, value: str) -> str:
        self._secrets.append(value)
        return value

    def __call__(self, text: str) -> str:
        for value in self._secrets:
            text = text.replace(value, "***")
        return text


class RehearsalLog:
    """Timestamped, redacted log written to stdout and a file."""

    def __init__(self, path: Path | None, redact: Redactor) -> None:
        self._path = path
        self._redact = redact
        self._lines: list[str] = []

    def section(self, title: str) -> None:
        self.line("")
        self.line(f"== {title} ==")

    def line(self, text: str) -> None:
        clean = self._redact(text)
        print(clean, flush=True)
        self._lines.append(clean)

    def block(self, text: str, indent: str = "  ") -> None:
        for raw in text.strip().splitlines():
            self.line(indent + raw)

    def save(self) -> None:
        if self._path is not None:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            # LF on every OS: the log is committed evidence (.gitattributes eol=lf).
            self._path.write_text("\n".join(self._lines) + "\n", encoding="utf-8", newline="\n")


class Rehearsal:
    """Runs the rehearsal; :meth:`cleanup` always runs."""

    def __init__(
        self, backend_python: Path, work_root: Path, log: RehearsalLog, redact: Redactor
    ) -> None:
        self._python = backend_python
        self._log = log
        self._redact = redact
        self._docker = DockerCli()
        run_id = secrets.token_hex(3)
        self._source = f"{PREFIX}-{run_id}-source"
        self._volume = f"{PREFIX}-{run_id}-backups"
        self._files_volume = f"{PREFIX}-{run_id}-api-data"
        self._containers: list[str] = []
        self._volumes: list[str] = []
        self._work = Path(tempfile.mkdtemp(prefix=f"{PREFIX}-{run_id}-", dir=work_root))
        self._port = PortGuard(PROTECTED_PORTS).choose()
        self._owner_password = redact.add(secrets.token_urlsafe(32))
        self._app_password = redact.add(secrets.token_urlsafe(32))
        self._backup_password = redact.add(secrets.token_urlsafe(32))

    # -- helpers ----------------------------------------------------------- #

    def _url(self, role: str, password: str) -> str:
        return f"postgresql+psycopg://{role}:{password}@127.0.0.1:{self._port}/{DATABASE}"

    def _backend_env(self, **extra: str) -> dict[str, str]:
        env = {
            key: value
            for key, value in os.environ.items()
            if not key.startswith("PG") and key not in {"DATABASE_URL", "MIGRATION_DATABASE_URL"}
        }
        env.update(
            APP_ENV="test",
            DATABASE_URL=self._url(APP_ROLE, self._app_password),
            MIGRATION_DATABASE_URL=self._url(OWNER, self._owner_password),
            MEDIFLOW_PROTECTED_DATABASE_PORTS=",".join(str(p) for p in sorted(PROTECTED_PORTS)),
            PYTHONDONTWRITEBYTECODE="1",
        )
        env.update(extra)
        return env

    def _backend(self, title: str, args: Sequence[str], **extra_env: str) -> str:
        started = time.monotonic()
        completed = subprocess.run(  # noqa: S603 - fixed interpreter, list arguments
            [str(self._python), *args],
            cwd=self._work,  # no backend/.env here
            env=self._backend_env(**extra_env),
            capture_output=True,
            text=True,
            timeout=600,
            check=False,
        )
        output = (completed.stdout + completed.stderr).strip()
        self._log.line(
            f"$ {title}  -> exit {completed.returncode} " f"({time.monotonic() - started:.1f} s)"
        )
        self._log.block(output)
        if completed.returncode != 0:
            raise RehearsalError(f"{title} failed")
        return output

    def _psql(self, role: str, password: str, sql: str, *, expect_failure: bool = False) -> str:
        completed = self._docker.run(
            [
                "exec",
                "-i",
                "-e",
                "PGPASSWORD",
                self._source,
                "psql",
                "-X",
                "-q",
                "-At",
                "-v",
                "ON_ERROR_STOP=1",
                "-h",
                "127.0.0.1",
                "-U",
                role,
                "-d",
                DATABASE,
                "-f",
                "-",
            ],
            stdin=sql,
            extra_env={"PGPASSWORD": password},
            check=False,
        )
        output = (completed.stdout + completed.stderr).strip()
        if expect_failure != (completed.returncode != 0):
            self._log.block(output)
            raise RehearsalError(f"psql as {role} {'succeeded' if expect_failure else 'failed'}")
        return output

    # -- steps ------------------------------------------------------------- #

    def start_source(self) -> None:
        self._log.section("1. Throwaway source database")
        if self._port in PROTECTED_PORTS:
            raise RehearsalError("refusing a protected port")
        self._containers.append(self._source)
        self._docker.run(
            [
                "run",
                "--detach",
                "--name",
                self._source,
                "--label",
                "com.mediflow.purpose=aud038-rehearsal",
                *HARDENING,
                "--tmpfs",
                "/var/run/postgresql",
                "--publish",
                f"127.0.0.1:{self._port}:5432",
                "--env",
                f"POSTGRES_USER={OWNER}",
                "--env",
                "POSTGRES_PASSWORD",
                "--env",
                f"POSTGRES_DB={DATABASE}",
                "--env",
                "POSTGRES_INITDB_ARGS=--data-checksums",
                IMAGE,
            ],
            extra_env={"POSTGRES_PASSWORD": self._owner_password},
        )
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            probe = self._docker.run(
                ["exec", self._source, "pg_isready", "-h", "127.0.0.1", "-U", OWNER],
                check=False,
            )
            if probe.returncode == 0:
                break
            time.sleep(1)
        else:
            raise RehearsalError("source database did not become ready")
        version = self._docker.run(["exec", self._source, "postgres", "--version"]).stdout.strip()
        self._log.line(
            f"container {self._source} on 127.0.0.1:{self._port} ({version}); "
            "uid 70, read-only rootfs, cap-drop ALL, no-new-privileges, data checksums"
        )

    def migrate(self) -> None:
        self._log.section("2. Deploy steps (owner login, MIGRATION_DATABASE_URL)")
        upgrade = (
            "import sys; from alembic import command; from alembic.config import Config; "
            "c = Config(sys.argv[1]); c.set_main_option('script_location', sys.argv[2]); "
            "command.upgrade(c, 'head')"
        )
        self._backend(
            "alembic upgrade head",
            ["-c", upgrade, str(BACKEND / "alembic.ini"), str(BACKEND / "alembic")],
        )
        self._backend("python -m app.db.setup_checkpoints", ["-m", "app.db.setup_checkpoints"])
        self._backend(
            f"python -m app.db.provision_roles --role {APP_ROLE}",
            ["-m", "app.db.provision_roles", "--role", APP_ROLE],
            MEDIFLOW_APP_DB_PASSWORD=self._app_password,
        )
        self._backend(
            f"python deploy/compose/bin/provision_backup_role.py --role {BACKUP_ROLE}",
            [str(BACKUP_ROLE_SCRIPT), "--role", BACKUP_ROLE],
            MEDIFLOW_BACKUP_DB_PASSWORD=self._backup_password,
        )

    def seed(self) -> None:
        self._log.section("3. Synthetic rows (as the least-privilege API login) and privileges")
        self._log.block(self._psql(APP_ROLE, self._app_password, SEED_SQL))
        denied = self._psql(
            BACKUP_ROLE,
            self._backup_password,
            "INSERT INTO patients (id) VALUES ('00000000-0000-4000-8000-000000000999');",
            expect_failure=True,
        )
        self._log.line(f"backup login write refused as expected: {denied.splitlines()[-1]}")
        denied = self._psql(
            APP_ROLE, self._app_password, "DROP TABLE patients;", expect_failure=True
        )
        self._log.line(f"API login DDL refused as expected: {denied.splitlines()[-1]}")

    def _backup_once(self, label: str, **env: str) -> str:
        secret = self._work / "backup_db_password"
        if not secret.exists():
            secret.write_text(self._backup_password, encoding="utf-8")
        name = f"{self._source.removesuffix('-source')}-backup-{label}"
        self._containers.append(name)
        settings = [arg for key, value in env.items() for arg in ("--env", f"{key}={value}")]
        completed = self._docker.run(
            [
                "run",
                "--rm",
                "--name",
                name,
                "--network",
                f"container:{self._source}",
                *HARDENING,
                "--env",
                "PGHOST=127.0.0.1",
                "--env",
                "PGPORT=5432",
                "--env",
                f"PGDATABASE={DATABASE}",
                "--env",
                f"PGUSER={BACKUP_ROLE}",
                "--env",
                "BACKUP_DB_PASSWORD_FILE=/run/secrets/backup_db_password",
                "--env",
                "BACKUP_FILES_SOURCE=/srv/api-data/patient-files",
                *settings,
                "--volume",
                f"{BACKUP_SCRIPT_DIR}:/opt/mediflow/backup:ro",
                "--volume",
                f"{self._volume}:/var/lib/postgresql",
                "--volume",
                f"{self._files_volume}:/srv/api-data:ro",
                "--volume",
                f"{secret}:/run/secrets/backup_db_password:ro",
                IMAGE,
                "/bin/sh",
                "/opt/mediflow/backup/backup.sh",
                "--once",
            ],
            check=False,
        )
        output = (completed.stdout + completed.stderr).strip()
        self._log.line(f"$ backup.sh --once ({label}) -> exit {completed.returncode}")
        self._log.block(output)
        if completed.returncode != 0:
            raise RehearsalError(f"backup run {label} failed")
        return output

    def _in_volume(self, label: str, script: str, *, read_only: bool = True) -> str:
        name = f"{self._source.removesuffix('-source')}-inspect-{label}"
        self._containers.append(name)
        mount = f"{self._volume}:/var/lib/postgresql" + (":ro" if read_only else "")
        return self._docker.run(
            [
                "run",
                "--rm",
                "--name",
                name,
                "--network",
                "none",
                *HARDENING,
                "--volume",
                mount,
                IMAGE,
                "/bin/sh",
                "-c",
                script,
            ]
        ).stdout.strip()

    def _add_patient(self, patient_id: str, last_name: str) -> None:
        # Both values are fixed literals from this module, never external input.
        sql = (
            "INSERT INTO patients (id, first_name, last_name, date_of_birth, sex, phone_number, "  # noqa: S608
            f"created_by_id) VALUES ('{patient_id}', 'Synthetic', '{last_name}', '2000-01-01', "
            "'female', '+910000000009', '00000000-0000-4000-8000-000000000002');"
            "SELECT 'patients=' || count(*) FROM patients;"
        )
        output = self._psql(APP_ROLE, self._app_password, sql)
        self._log.line(f"wrote one synthetic patient as {APP_ROLE}; live source now {output}")

    def _seed_files(self) -> None:
        """Two synthetic attachments on a volume laid out like api-data."""

        self._volumes.append(self._files_volume)
        name = f"{self._source.removesuffix('-source')}-files"
        self._containers.append(name)
        self._docker.run(
            [
                "run",
                "--rm",
                "--name",
                name,
                "--network",
                "none",
                "--read-only",
                "--cap-drop",
                "ALL",
                "--security-opt",
                "no-new-privileges:true",
                "--volume",
                f"{self._files_volume}:/srv/api-data",
                IMAGE,
                "/bin/sh",
                "-c",
                SEED_FILES_SCRIPT,
            ]
        )
        self._log.line("api-data volume: 2 synthetic patient attachments written")

    def backup(self) -> None:
        self._log.section("4. Scheduled-backup script, run three times (retention check)")
        self._volumes.append(self._volume)
        self._docker.run(
            ["volume", "create", "--label", "com.mediflow.purpose=aud038-rehearsal", self._volume]
        )
        self._seed_files()
        self._backup_once("1")
        time.sleep(1.5)
        self._backup_once("2")
        # Age the first backup by 30 days, then run with keep-min 2 / 14 days:
        # it must be pruned while the two newest survive.
        self._in_volume(
            "age",
            "set -e; f=$(ls -1tr /var/lib/postgresql/dumps/*.manifest.json | head -n1); "
            'b=${f%.manifest.json}; touch -d \'2026-10-01 00:00:00\' "$f" "$b.dump"',
            read_only=False,
        )
        # A write between runs: the newest backup must carry it, older ones not.
        self._add_patient("00000000-0000-4000-8000-000000000104", "Patient-Four")
        time.sleep(1.5)
        self._backup_once("3", BACKUP_KEEP_MIN="2", BACKUP_RETENTION_DAYS="14")
        # A write after the last backup: a restore must NOT contain it (this is
        # exactly the data an RPO allows to be lost).
        self._add_patient("00000000-0000-4000-8000-000000000105", "Patient-Five")
        listing = self._in_volume(
            "list", "ls -l /var/lib/postgresql/dumps; echo; cat /var/lib/postgresql/metrics/*.prom"
        )
        self._log.line("backups volume after the third run:")
        self._log.block(listing, indent="    ")
        manifests = [line for line in listing.splitlines() if line.endswith(".manifest.json")]
        if len(manifests) != 2:
            raise RehearsalError(f"retention kept {len(manifests)} backups, expected 2")
        self._log.line("retention: oldest (aged 30 days) pruned, newest 2 kept - as configured")
        check = self._docker.run(
            [
                "run",
                "--rm",
                "--name",
                f"{self._source.removesuffix('-source')}-check",
                "--network",
                "none",
                *HARDENING,
                "--env",
                "PGHOST=unused",
                "--env",
                f"PGDATABASE={DATABASE}",
                "--env",
                f"PGUSER={BACKUP_ROLE}",
                "--volume",
                f"{BACKUP_SCRIPT_DIR}:/opt/mediflow/backup:ro",
                "--volume",
                f"{self._volume}:/var/lib/postgresql:ro",
                IMAGE,
                "/bin/sh",
                "/opt/mediflow/backup/backup.sh",
                "--check",
            ],
            check=False,
        )
        self._log.line(f"$ backup.sh --check -> exit {check.returncode} (0 = fresh backup present)")
        if check.returncode != 0:
            raise RehearsalError("backup healthcheck failed")

    def export(self) -> Path:
        self._log.section("5. Copy the retained backups off the volume (as an operator would)")
        target = self._work / "exported"
        target.mkdir()
        name = f"{self._source.removesuffix('-source')}-export"
        self._containers.append(name)
        self._docker.run(
            [
                "run",
                "--rm",
                "--name",
                name,
                "--network",
                "none",
                *HARDENING,
                "--volume",
                f"{self._volume}:/var/lib/postgresql:ro",
                "--volume",
                f"{target}:/export",
                IMAGE,
                "/bin/sh",
                "-c",
                "cp /var/lib/postgresql/dumps/*.dump /var/lib/postgresql/dumps/*.manifest.json "
                "/var/lib/postgresql/dumps/*.files.tar.gz /export/",
            ]
        )
        for path in sorted(target.iterdir()):
            self._log.line(f"  {path.name}  {path.stat().st_size} bytes")
        newest = max(target.glob("*.manifest.json"), key=lambda p: p.name)
        manifest = json.loads(newest.read_text(encoding="utf-8"))
        source = manifest["source"]
        self._log.line(f"newest manifest: {newest.name}")
        self._log.line(
            f"  alembic_version {source['alembic_version']}, "
            f"{len(source['table_row_counts'])} tables, "
            f"toc_entries {manifest['toc_entries']}, "
            f"consistency: {manifest['consistency']}"
        )
        self._log.line(
            "  non-empty tables at backup time: "
            + ", ".join(f"{t}={n}" for t, n in sorted(source["table_row_counts"].items()) if n)
        )
        if source["table_row_counts"].get("patients") != 4:
            raise RehearsalError("the newest backup does not hold the write made before it")
        self._log.line(
            "  newest backup holds the patient written before it (4) and not the one written "
            "after it (live source has 5)"
        )
        return target

    def _drill(self, args: Sequence[str]) -> tuple[int, str]:
        completed = subprocess.run(  # noqa: S603 - this interpreter, list arguments
            [sys.executable, str(DRILL_SCRIPT), *args],
            capture_output=True,
            text=True,
            timeout=900,
            check=False,
        )
        return completed.returncode, (completed.stdout + completed.stderr).strip()

    def drill(self, backup_dir: Path) -> None:
        self._log.section("6. Restore drill: scripts/ops/restore_drill.py")
        self._log.line("$ python scripts/ops/restore_drill.py --backup-dir <exported>")
        code, output = self._drill(["--backup-dir", str(backup_dir)])
        self._log.block(output, indent="")
        self._log.line(f"(exit {code})")
        if code != 0:
            raise RehearsalError("the restore drill failed")

    def negative_drills(self, backup_dir: Path) -> None:
        self._log.section("7. Negative drills (must not pass)")
        code, output = self._drill(["--backup-dir", str(backup_dir), "--port", "5544"])
        self._log.line(f"$ restore_drill.py --port 5544 -> exit {code}: {output.splitlines()[-1]}")
        if code != 2:
            raise RehearsalError("the drill did not refuse a protected port")

        tampered = self._work / "tampered"
        tampered.mkdir()
        newest = max(backup_dir.glob("*.manifest.json"), key=lambda p: p.name)
        manifest = json.loads(newest.read_text(encoding="utf-8"))
        shutil.copy2(newest, tampered / newest.name)
        dump = bytearray((backup_dir / manifest["dump_file"]).read_bytes())
        dump[len(dump) // 2] ^= 0xFF
        (tampered / manifest["dump_file"]).write_bytes(bytes(dump))
        code, output = self._drill(["--backup-dir", str(tampered)])
        failing = [line for line in output.splitlines() if "[FAIL]" in line or "RESULT" in line]
        self._log.line(f"$ restore_drill.py on a dump with one flipped byte -> exit {code}")
        self._log.block("\n".join(failing))
        if code != 1:
            raise RehearsalError("the drill did not fail on a tampered dump")

    def cleanup(self) -> None:
        self._log.section("8. Cleanup")
        for name in reversed(self._containers):
            self._docker.run(["rm", "--force", "--volumes", name], check=False)
        for volume in self._volumes:
            self._docker.run(["volume", "rm", "--force", volume], check=False)
        shutil.rmtree(self._work, ignore_errors=True)
        left = self._docker.run(
            ["ps", "-a", "--filter", "name=mediflow-aud038-", "--format", "{{.Names}}"], check=False
        ).stdout.split()
        volumes = self._docker.run(
            ["volume", "ls", "--filter", "name=mediflow-aud038-", "--format", "{{.Name}}"],
            check=False,
        ).stdout.split()
        self._log.line(f"containers named mediflow-aud038-* remaining: {left or 'none'}")
        self._log.line(f"volumes named mediflow-aud038-* remaining: {volumes or 'none'}")
        self._log.line(f"work directory (generated secrets) deleted: {not self._work.exists()}")

    def run(self) -> int:
        try:
            self.start_source()
            self.migrate()
            self.seed()
            self.backup()
            exported = self.export()
            self.drill(exported)
            self.negative_drills(exported)
            outcome = 0
        except (RehearsalError, DrillError) as exc:
            self._log.line(f"REHEARSAL FAILED: {exc}")
            outcome = 1
        finally:
            self.cleanup()
        self._log.section("Result")
        self._log.line("REHEARSAL: " + ("PASS" if outcome == 0 else "FAIL"))
        return outcome


def default_backend_python() -> Path:
    windows = BACKEND / ".venv" / "Scripts" / "python.exe"
    return windows if windows.exists() else BACKEND / ".venv" / "bin" / "python"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", maxsplit=1)[0])
    parser.add_argument("--backend-python", type=Path, default=default_backend_python())
    parser.add_argument(
        "--work-dir",
        type=Path,
        default=Path(tempfile.gettempdir()),
        help="parent of the temporary work directory (outside the repository)",
    )
    parser.add_argument("--log", type=Path)
    args = parser.parse_args(argv)
    work_root = args.work_dir.resolve()
    if work_root == REPOSITORY_ROOT or REPOSITORY_ROOT in work_root.parents:
        print(
            "REFUSED: the work directory holds generated secrets and must be outside the "
            "repository."
        )
        return 2
    redact = Redactor()
    log = RehearsalLog(args.log, redact)
    log.line(f"MediFlow AUD-038 backup/restore rehearsal  {datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}")
    log.line(f"repository head commit: {_git_head()}  (working tree may carry uncommitted work)")
    try:
        outcome = Rehearsal(args.backend_python, work_root, log, redact).run()
    finally:
        log.save()
    return outcome


def _git_head() -> str:
    completed = subprocess.run(  # noqa: S603,S607 - read-only git query
        ["git", "-C", str(REPOSITORY_ROOT), "rev-parse", "--short", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    return completed.stdout.strip() or "unknown"


if __name__ == "__main__":
    sys.exit(main())
