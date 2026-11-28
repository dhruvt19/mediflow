"""Run orphaned phase12-fixture tests (not in any CI selection) in an owned ephemeral DB."""
from __future__ import annotations
import subprocess, sys
from pathlib import Path
BACKEND = Path.cwd().resolve(); sys.path.insert(0, str(BACKEND))
from phase12_e2e.ephemeral_environment import EphemeralEnvironment  # noqa: E402

def main() -> int:
    evidence = Path(sys.argv[1]).resolve(); tests = sys.argv[2:]
    env = EphemeralEnvironment(evidence)
    try:
        env.create(); env.phase = "init"; env.initialize(); env.initialize_rag(); env.phase = "pytest"
        return subprocess.run([sys.executable, "-m", "pytest", "--noconftest", "-p", "phase12_e2e.fixtures",
            "-p", "ci_offline_guard", "-p", "no:cacheprovider", "-q", "-ra", "--tb=short",
            f"--junitxml={evidence / 'orphans.xml'}", *tests], cwd=BACKEND, env=env.environment,
            check=False, timeout=900).returncode
    finally:
        env.cleanup()

if __name__ == "__main__":
    sys.exit(main())
