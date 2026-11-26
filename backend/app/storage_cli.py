"""Operator CLI for attachment storage recovery (Stage 3, finding A10).

python -m app.storage_cli process-deletions [--limit N]
python -m app.storage_cli reconcile [--apply] [--retention-hours H] [--verify-checksums]

``reconcile`` is a dry run unless ``--apply`` is given. See
``docs/stage-3/ATTACHMENT_STORAGE_PROTOCOL.md``.
"""

from __future__ import annotations

import argparse
import json
from datetime import timedelta

from app.core.config import get_settings
from app.services.file_storage import LocalFileStorage
from app.services.storage_maintenance import (
    DEFAULT_RETENTION,
    SqlCatalogue,
    process_pending_deletions,
    reconcile,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="MediFlow attachment storage maintenance")
    sub = parser.add_subparsers(dest="command", required=True)
    process = sub.add_parser("process-deletions", help="Finish committed deletion jobs")
    process.add_argument("--limit", type=int, default=100)
    rec = sub.add_parser("reconcile", help="Compare stored objects with the catalogue")
    rec.add_argument("--apply", action="store_true", help="Delete reclaimable objects")
    rec.add_argument(
        "--retention-hours",
        type=float,
        default=DEFAULT_RETENTION.total_seconds() / 3600,
        help="Only objects older than this may be reclaimed (default 24)",
    )
    rec.add_argument("--verify-checksums", action="store_true")
    args = parser.parse_args(argv)

    from app.db.session import SessionLocal

    storage = LocalFileStorage(get_settings().file_storage_root)
    if args.command == "process-deletions":
        report = process_pending_deletions(SessionLocal, storage, limit=args.limit)
        print(json.dumps(report.as_dict(), indent=2))
        return 0 if report.still_pending == 0 else 1
    with SessionLocal() as session:
        result = reconcile(
            SqlCatalogue(session),
            storage,
            retention=timedelta(hours=args.retention_hours),
            apply=args.apply,
            verify_checksums=args.verify_checksums,
        )
    print(json.dumps(result.as_dict(), indent=2))
    return 0 if not (result.missing_objects or result.integrity_mismatches) else 1


if __name__ == "__main__":
    raise SystemExit(main())
