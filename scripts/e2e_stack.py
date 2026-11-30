"""Run the Playwright E2E suite against a throwaway MediFlow stack (AUD-031).

    cd frontend && npm run e2e [-- <playwright arguments>]
    python scripts/e2e_stack.py [--frontend dev|production] [--evidence-dir DIR]
                                [-- <playwright arguments>]

Everything the run uses is created for it and removed afterwards, even when a
step or a test fails or the run is interrupted:

1. a new PostgreSQL container on a free high port, memory-backed, from the
   backend's own ``EphemeralEnvironment`` harness (identity-checked removal);
2. ``alembic upgrade head`` and ``python -m app.db.setup_checkpoints``;
3. one administrator and one doctor whose passwords are generated here and
   exist only in this process's memory and the child processes' environment;
4. the API under uvicorn with ``APP_ENV=test``: the deterministic
   ``FakeLlmClient`` answers every model call, no provider key is present and
   Elasticsearch/Qdrant point at a closed port, so nothing leaves the machine;
5. the frontend: ``next dev`` in place (it writes only ``.next/dev``, never the
   production build in ``.next``), or with ``--frontend production`` a
   standalone production build made in a temporary copy of the frontend.

Every backend process runs in an empty temporary directory, so no developer
``.env`` file is read, and every database setting points at the new container.
Server logs go to the evidence directory with generated secrets redacted.
"""

from __future__ import annotations

import argparse
import contextlib
import os
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import IO

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
PROTECTED_PORTS = frozenset({5543, 5544, 5545})

sys.path.insert(0, str(BACKEND))

from phase12_e2e.ephemeral_environment import EphemeralEnvironment  # noqa: E402
from phase12_e2e.ephemeral_rag import ephemeral_port  # noqa: E402

ALEMBIC_UPGRADE = (
    "import sys\n"
    "from alembic import command\n"
    "from alembic.config import Config\n"
    "config = Config(sys.argv[1])\n"
    "config.set_main_option('script_location', sys.argv[2])\n"
    "command.upgrade(config, 'head')\n"
)

SEED_USERS = (
    "import os\n"
    "from app.db.session import SessionLocal\n"
    "from app.models.enums import UserRole\n"
    "from app.schemas.user import UserCreate\n"
    "from app.services.auth_service import AuthService\n"
    "def payload(role, prefix):\n"
    "    return UserCreate(email=os.environ[prefix + '_EMAIL'],\n"
    "                      password=os.environ[prefix + '_PASSWORD'],\n"
    "                      full_name=os.environ[prefix + '_NAME'], role=role)\n"
    "with SessionLocal() as session:\n"
    "    auth = AuthService(session)\n"
    "    admin = auth.provision_admin(payload(UserRole.ADMIN, 'E2E_ADMIN'))\n"
    "    auth.create_user(payload(UserRole.DOCTOR, 'E2E_DOCTOR'), created_by=admin)\n"
    "print('Seeded one administrator and one doctor')\n"
)


class StackError(RuntimeError):
    """A stack component failed to start; details are in the evidence logs."""


def free_port() -> int:
    for _ in range(32):
        port = ephemeral_port()
        if port not in PROTECTED_PORTS:
            return port
    raise StackError("No free high port")


def generated_password() -> str:
    # Letters and digits are guaranteed for the backend's new-password policy.
    return "E2e-" + secrets.token_urlsafe(24) + "-7q"


class Stack:
    """Owns every process, directory and container of one run."""

    def __init__(self, evidence: Path, frontend_mode: str) -> None:
        self.evidence = evidence.resolve()
        self.evidence.mkdir(parents=True, exist_ok=True)
        self.frontend_mode = frontend_mode
        self.private = Path(tempfile.mkdtemp(prefix="mediflow-e2e-"))
        self.database = EphemeralEnvironment(self.evidence / "database")
        self.processes: list[tuple[str, subprocess.Popen[bytes], IO[bytes]]] = []
        self.secrets: set[str] = set()
        self.logs_started: set[str] = set()
        self.next_env_backup: bytes | None = None
        self.frontend_copy: Path | None = None
        self.run_id = self.database.run_id
        self.users = {
            "ADMIN": (f"e2e.admin.{self.run_id}@example.com", "E2E Administrator"),
            "DOCTOR": (f"e2e.doctor.{self.run_id}@example.com", f"Dr E2E {self.run_id[:6]}"),
        }
        self.passwords = {role: generated_password() for role in self.users}
        self.secrets.update(self.passwords.values())

    # --- process helpers ----------------------------------------------------

    def _log(self, name: str) -> IO[bytes]:
        """This run's log: replaced on first use, appended to afterwards."""
        mode = "ab" if name in self.logs_started else "wb"
        self.logs_started.add(name)
        return (self.evidence / f"{name}.log").open(mode)

    def run(self, name: str, command: list[str], *, cwd: Path, env: dict[str, str]) -> None:
        with self._log(name) as log:
            result = subprocess.run(
                command, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=600
            )
        if result.returncode:
            raise StackError(f"{name} failed (exit {result.returncode}); see {name}.log")

    def start(self, name: str, command: list[str], *, cwd: Path, env: dict[str, str]) -> None:
        log = self._log(name)
        options: dict[str, object] = {}
        if os.name == "nt":
            options["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            options["start_new_session"] = True
        process = subprocess.Popen(
            command, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT, **options
        )
        self.processes.append((name, process, log))

    def wait_until_ready(self, name: str, url: str, timeout: float) -> None:
        process = next(process for label, process, _ in self.processes if label == name)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise StackError(f"{name} exited during startup; see {name}.log")
            try:
                with urllib.request.urlopen(url, timeout=5) as response:
                    if response.status < 500:
                        return
            except urllib.error.HTTPError as error:
                if error.code < 500:
                    return
            except OSError:
                pass
            time.sleep(1)
        raise StackError(f"{name} was not ready within {int(timeout)}s; see {name}.log")

    @staticmethod
    def _stop(process: subprocess.Popen[bytes]) -> None:
        if process.poll() is not None:
            return
        if os.name == "nt":
            # The whole tree: next dev and uvicorn start worker processes.
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                capture_output=True,
                check=False,
                timeout=60,
            )
        else:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGTERM)
        try:
            process.wait(timeout=30)
        except subprocess.TimeoutExpired:
            if os.name != "nt":
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=30)

    # --- stack ----------------------------------------------------------------

    def backend_environment(self) -> dict[str, str]:
        url = self.database.environment["DATABASE_URL"]
        environment = dict(self.database.environment)
        environment.update(
            APP_ENV="test",
            DATABASE_URL=url,
            MIGRATION_DATABASE_URL=url,
            TEST_DATABASE_URL=url,
            PYTHONPATH=str(BACKEND),
            PYTHONUNBUFFERED="1",
            LLM_API_KEY="",
            LLM_LIVE_TESTS="false",
            EVALUATION_LIVE="false",
            MCP_GATEWAY_ENABLED="false",
            TRAFFIC_CONTROLS_ENABLED="false",
            FILE_STORAGE_ROOT=str(self.private / "files"),
            TRAFFIC_STORE_PATH=str(self.private / "traffic.sqlite3"),
            HF_HOME=str(self.private / "huggingface"),
        )
        for role, (email, name) in self.users.items():
            environment[f"E2E_{role}_EMAIL"] = email
            environment[f"E2E_{role}_NAME"] = name
        self.secrets.update(
            value
            for key, value in environment.items()
            if value
            and len(value) >= 12
            and any(part in key for part in ("PASSWORD", "SECRET", "TOKEN", "KEY", "DATABASE_URL"))
        )
        return environment

    def provision_database(self) -> dict[str, str]:
        self.database.create()
        environment = self.backend_environment()
        python = sys.executable
        self.run(
            "migrations",
            [
                python,
                "-c",
                ALEMBIC_UPGRADE,
                str(BACKEND / "alembic.ini"),
                str(BACKEND / "alembic"),
            ],
            cwd=self.private,
            env=environment,
        )
        self.run(
            "migrations",
            [python, "-m", "app.db.setup_checkpoints"],
            cwd=self.private,
            env=environment,
        )
        seed_environment = dict(environment)
        for role, password in self.passwords.items():
            seed_environment[f"E2E_{role}_PASSWORD"] = password
        self.run("seed", [python, "-c", SEED_USERS], cwd=self.private, env=seed_environment)
        return environment

    def start_api(self, environment: dict[str, str]) -> str:
        port = free_port()
        self.start(
            "api",
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--app-dir",
                str(BACKEND),
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--no-proxy-headers",
            ],
            cwd=self.private,
            env=environment,
        )
        url = f"http://127.0.0.1:{port}"
        self.wait_until_ready("api", f"{url}/api/v1/ready", timeout=180)
        return url

    def frontend_environment(self, api_url: str, port: int) -> dict[str, str]:
        environment = dict(os.environ)
        for key in list(environment):
            if key.startswith(("E2E_", "PHASE12_")) or key in {"DATABASE_URL", "NODE_ENV"}:
                environment.pop(key)
        origin = f"http://127.0.0.1:{port}"
        environment.update(
            BACKEND_API_URL=api_url,
            # Only this app's own origin; a developer .env.local cannot widen it.
            MEDIFLOW_ALLOWED_ORIGINS=origin,
            NEXT_TELEMETRY_DISABLED="1",
            PORT=str(port),
            HOSTNAME="127.0.0.1",
        )
        return environment

    def start_frontend(self, api_url: str) -> str:
        port = free_port()
        environment = self.frontend_environment(api_url, port)
        node = shutil.which("node") or "node"
        if self.frontend_mode == "dev":
            next_env = FRONTEND / "next-env.d.ts"
            self.next_env_backup = next_env.read_bytes() if next_env.exists() else None
            next_bin = FRONTEND / "node_modules" / "next" / "dist" / "bin" / "next"
            command = [node, str(next_bin), "dev", "--port", str(port), "--hostname", "127.0.0.1"]
            self.start("frontend", command, cwd=FRONTEND, env=environment)
        else:
            standalone = self.build_production_copy(environment)
            environment["NODE_ENV"] = "production"
            self.start("frontend", [node, "server.js"], cwd=standalone, env=environment)
        url = f"http://127.0.0.1:{port}"
        self.wait_until_ready("frontend", f"{url}/login", timeout=300)
        return url

    def build_production_copy(self, environment: dict[str, str]) -> Path:
        """`next build` in a full copy (node_modules copied, not linked) of the frontend."""
        self.frontend_copy = Path(tempfile.mkdtemp(prefix="mediflow-e2e-frontend-"))
        target = self.frontend_copy / "frontend"
        excluded = [".next", "test-results", "playwright-report", ".env.local", ".env"]
        if os.name == "nt":
            # robocopy copes with node_modules path lengths; codes below 8 are success.
            result = subprocess.run(
                ["robocopy", str(FRONTEND), str(target), "/E", "/NFL", "/NDL", "/NJH", "/NJS"]
                + ["/NP", "/XD", *(str(FRONTEND / name) for name in excluded[:3])]
                + ["/XF", *excluded[3:]],
                capture_output=True,
                check=False,
                timeout=1800,
            )
            if result.returncode >= 8:
                raise StackError("Copying the frontend for the production build failed")
        else:
            shutil.copytree(
                FRONTEND, target, symlinks=True, ignore=shutil.ignore_patterns(*excluded)
            )
        build_environment = dict(environment, NODE_ENV="production")
        next_bin = target / "node_modules" / "next" / "dist" / "bin" / "next"
        node = shutil.which("node") or "node"
        self.run(
            "frontend-build", [node, str(next_bin), "build"], cwd=target, env=build_environment
        )
        standalone = target / ".next" / "standalone"
        shutil.copytree(target / ".next" / "static", standalone / ".next" / "static")
        if (target / "public").exists():
            shutil.copytree(target / "public", standalone / "public")
        return standalone

    def run_playwright(self, base_url: str, arguments: list[str]) -> int:
        environment = self.frontend_environment("http://127.0.0.1:9", 9)
        environment.update(
            E2E_BASE_URL=base_url,
            E2E_RUN_ID=self.run_id,
            E2E_FRONTEND_MODE=self.frontend_mode,
            E2E_RESULTS_DIR=str(self.evidence),
        )
        for role, (email, name) in self.users.items():
            environment[f"E2E_{role}_EMAIL"] = email
            environment[f"E2E_{role}_NAME"] = name
            environment[f"E2E_{role}_PASSWORD"] = self.passwords[role]
        cli = FRONTEND / "node_modules" / "@playwright" / "test" / "cli.js"
        node = shutil.which("node") or "node"
        return subprocess.run(
            [node, str(cli), "test", *arguments], cwd=FRONTEND, env=environment, check=False
        ).returncode

    # --- teardown -------------------------------------------------------------

    def teardown(self) -> list[str]:
        """Attempt every step, newest process first; report what could not be undone."""
        problems: list[str] = []
        for name, process, _ in reversed(self.processes):
            self._attempt(f"stop {name}", lambda process=process: self._stop(process), problems)
        steps: list[tuple[str, Callable[[], None]]] = [
            ("close logs", self._close_logs),
            ("restore next-env.d.ts", self._restore_next_env),
            ("remove database container", self.database.cleanup),
            ("remove temporary directories", self._remove_directories),
            ("redact logs", self._redact_evidence),
        ]
        for label, step in steps:
            self._attempt(label, step, problems)
        return problems

    @staticmethod
    def _attempt(label: str, step: Callable[[], None], problems: list[str]) -> None:
        try:
            step()
        except Exception as error:  # noqa: BLE001 - every cleanup step must be attempted
            problems.append(f"{label}: {type(error).__name__}")

    def _close_logs(self) -> None:
        for _, _, log in self.processes:
            log.close()

    def _restore_next_env(self) -> None:
        next_env = FRONTEND / "next-env.d.ts"
        if self.next_env_backup is not None and next_env.read_bytes() != self.next_env_backup:
            next_env.write_bytes(self.next_env_backup)

    def _remove_directories(self) -> None:
        for directory in (self.private, self.frontend_copy, self.database.private):
            if directory is not None:
                shutil.rmtree(directory, ignore_errors=True)
        leftovers = [
            str(path)
            for path in (self.private, self.frontend_copy, self.database.private)
            if path and path.exists()
        ]
        if leftovers:
            raise StackError("Temporary directories could not be removed: " + ", ".join(leftovers))

    def redact(self, text: str) -> str:
        for value in sorted(self.secrets, key=len, reverse=True):
            if len(value) >= 8:
                text = text.replace(value, "[REDACTED]")
        return text

    def _redact_evidence(self) -> None:
        for path in self.evidence.rglob("*"):
            if not path.is_file() or path.suffix not in {".log", ".json", ".xml", ".txt"}:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            redacted = self.redact(text)
            if redacted != text:
                path.write_text(redacted, encoding="utf-8")


def parse_arguments(argv: list[str]) -> tuple[argparse.Namespace, list[str]]:
    own, playwright = argv, []
    if "--" in argv:
        own, playwright = argv[: argv.index("--")], argv[argv.index("--") + 1 :]
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--frontend", choices=("dev", "production"), default="dev")
    parser.add_argument(
        "--evidence-dir",
        type=Path,
        default=FRONTEND / "test-results" / "e2e-stack",
        help="server logs and the JUnit report (default: frontend/test-results/e2e-stack)",
    )
    return parser.parse_args(own), playwright


def main(argv: list[str]) -> int:
    arguments, playwright = parse_arguments(argv)

    def interrupted(signum: int, _frame: object) -> None:
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGTERM, interrupted)
    stack = Stack(arguments.evidence_dir, arguments.frontend)
    status = 1
    try:
        print(f"E2E run {stack.run_id}: provisioning a new PostgreSQL container", flush=True)
        environment = stack.provision_database()
        print("Starting the API (APP_ENV=test, deterministic fake LLM)", flush=True)
        api_url = stack.start_api(environment)
        print(f"Starting the frontend ({arguments.frontend})", flush=True)
        base_url = stack.start_frontend(api_url)
        print(f"Stack ready at {base_url}; running Playwright", flush=True)
        status = stack.run_playwright(base_url, playwright)
    except (StackError, RuntimeError, OSError, subprocess.SubprocessError) as error:
        message = stack.redact(f"{type(error).__name__}: {error}")
        print(f"E2E stack failed: {message} (logs: {stack.evidence})", file=sys.stderr)
    finally:
        problems = stack.teardown()
        if problems:
            status = status or 1
            print("Cleanup incomplete: " + "; ".join(problems), file=sys.stderr)
        else:
            print("Stack removed: processes stopped, container and temporary data deleted")
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
