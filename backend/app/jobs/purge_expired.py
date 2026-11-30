"""Purge rows that exist only for a bounded time (AUD-040, AUD-041).

* idempotency records older than ``idempotency_retention_hours`` - their stored
  response bodies can contain patient data;
* revoked access tokens past their own expiry - a revocation is only needed
  while the token could still be accepted.

Idempotent and safe to run at any frequency; schedule it hourly
(``compose.production.yml`` runs it as the ``maintenance`` service). Prints
counts only - never row contents.

    python -m app.jobs.purge_expired
"""

from __future__ import annotations

import json
import sys
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.repositories.revoked_token_repository import RevokedTokenRepository
from app.services.idempotency_service import purge_expired_idempotency_keys


@dataclass(frozen=True, slots=True)
class PurgeReport:
    idempotency_keys: int
    revoked_tokens: int


class ExpiredRowPurger:
    """Deletes expired idempotency records and revocations in one run."""

    def __init__(self, session: Session, settings: Settings) -> None:
        self._session = session
        self._settings = settings

    def run(self) -> PurgeReport:
        keys = purge_expired_idempotency_keys(
            self._session, retention=timedelta(hours=self._settings.idempotency_retention_hours)
        )
        tokens = RevokedTokenRepository(self._session).purge_expired(now=datetime.now(UTC))
        self._session.commit()
        return PurgeReport(idempotency_keys=keys, revoked_tokens=tokens)


def main() -> int:
    from app.db.session import SessionLocal

    with SessionLocal() as session:
        report = ExpiredRowPurger(session, get_settings()).run()
    print(json.dumps({"event": "maintenance.purge_expired", **asdict(report)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
