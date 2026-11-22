"""Constrain operator evidence and backups to the configured private quota directory."""

from pathlib import Path


class ReconciliationEvidence:
    """A CLI argument cannot redirect reconciliation IO into unrelated user files."""

    def __init__(self, store: Path) -> None:
        self.store = store.resolve(strict=True)
        self.root = self.store.parent

    def terminal_record(self, candidate: Path) -> bytes:
        """Read a bounded existing JSON record within the approved store directory."""
        resolved = candidate.resolve(strict=True)
        if (
            candidate.is_symlink()
            or not resolved.is_relative_to(self.root)
            or not resolved.is_file()
            or resolved.suffix != ".json"
            or resolved.stat().st_size > 65_536
        ):
            raise ValueError("Terminal evidence must be a private bounded JSON record")
        return resolved.read_bytes()

    def new_backup(self, candidate: Path) -> Path:
        """Permit a fresh SQLite backup only alongside the configured quota store."""
        resolved = candidate.resolve()
        if (
            candidate.is_symlink()
            or not resolved.is_relative_to(self.root)
            or resolved.suffix != ".sqlite3"
            or resolved.exists()
        ):
            raise ValueError("Backup must be a new SQLite file in the private store directory")
        return resolved
