"""Durable single-host request quotas and provider admission.

SQLite transactions serialize workers on the same local filesystem. This is
not a multi-host backend. Counters contain HMAC identities, never patient data.
Every provider attempt consumes one daily call credit, even on uncertain
failure. Credits are not money or tokens and are never refunded. An unknown
provider outcome holds its concurrency slot for the whole lease window
(``provider_lease_seconds``, far longer than the LLM client timeout), so a call
that may still be running at the provider is never doubled up. After the
window the slot is free again: a single timeout must not disable AI for good
(independent audit AUD-004). The expired lease stays recorded, is still listed
by ``status()`` and can still be reconciled by the operator; its credit stays spent.
"""

from __future__ import annotations

import hashlib
import hmac
import sqlite3
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.core.config import Settings, get_settings
from app.core.exceptions import AppError

provider_actor: ContextVar[str] = ContextVar("provider_actor", default="operator")


class TrafficRejected(AppError):
    status_code = 429
    error_code = "usage_limit_exceeded"

    def __init__(self, retry_after: int = 60) -> None:
        self.retry_after = max(1, retry_after)
        super().__init__(f"Usage limit reached. Try again in {self.retry_after} seconds.")


class TrafficUnavailable(AppError):
    status_code = 503
    error_code = "usage_controls_unavailable"

    def __init__(self) -> None:
        self.retry_after = 60
        super().__init__("Usage controls are unavailable. Try again later.")


class ProviderInputTooLarge(AppError):
    status_code = 413
    error_code = "provider_input_too_large"

    def __init__(self) -> None:
        super().__init__("The AI input exceeds the configured capacity.")


@dataclass(frozen=True)
class TerminalEvidence:
    """Trusted operator's independent terminal evidence, never a TTL inference."""

    reference_sha256: str
    provider_request_reference: str
    outcome: str
    operator: str

    def __post_init__(self) -> None:
        if (
            not all(
                isinstance(value, str)
                for value in (
                    self.reference_sha256,
                    self.provider_request_reference,
                    self.outcome,
                    self.operator,
                )
            )
            or len(self.reference_sha256) != 64
            or any(char not in "0123456789abcdef" for char in self.reference_sha256)
            or self.outcome not in {"completed", "failed", "cancelled", "not_executed"}
            or not self.provider_request_reference.strip()
            or not self.operator.strip()
            or len(self.provider_request_reference) > 256
            or len(self.operator) > 128
        ):
            raise ValueError("Independent terminal evidence metadata is required.")


class TrafficControls:
    """Atomic quotas and provider leases on one persistent, shared host file."""

    def __init__(
        self,
        settings: Settings,
        *,
        clock: Callable[[], float] = time.time,
        initialize: bool = False,
    ) -> None:
        self.settings = settings
        self.clock = clock
        self.path = Path(settings.traffic_store_path).resolve()
        self.secret = settings.traffic_key_secret
        if len(self.secret) < 32:
            raise TrafficUnavailable()
        if (
            settings.app_env.value in {"production", "staging"}
            and not Path(settings.traffic_store_path).is_absolute()
        ):
            raise TrafficUnavailable()
        try:
            if initialize:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.touch(exist_ok=False)  # Refuse to repair/replace an existing store.
            with sqlite3.connect(self.path.as_uri() + "?mode=rw", uri=True, timeout=2) as db:
                if initialize:
                    db.execute("PRAGMA journal_mode=DELETE")
                    db.execute("PRAGMA synchronous=EXTRA")
                    db.execute(
                        "CREATE TABLE IF NOT EXISTS counters ("
                        "key TEXT NOT NULL, end INTEGER NOT NULL, used INTEGER NOT NULL, "
                        "PRIMARY KEY(key,end))"
                    )
                    db.execute("CREATE INDEX IF NOT EXISTS counter_expiry ON counters(end)")
                    db.execute(
                        "CREATE TABLE IF NOT EXISTS leases (id TEXT PRIMARY KEY, "
                        "subject TEXT NOT NULL, expires INTEGER NOT NULL, "
                        "uncertain INTEGER NOT NULL)"
                    )
                    db.execute("CREATE TABLE metadata (key_tag TEXT NOT NULL)")
                    db.execute("INSERT INTO metadata VALUES (?)", (self.identity("store", "v1"),))
                    db.execute("PRAGMA user_version=1")
                if db.execute("PRAGMA journal_mode").fetchone()[0] != "delete":
                    raise TrafficUnavailable()
                if db.execute("PRAGMA user_version").fetchone()[0] != 1:
                    raise TrafficUnavailable()
                db.execute("SELECT key,end,used FROM counters LIMIT 0")
                db.execute("SELECT id,subject,expires,uncertain FROM leases LIMIT 0")
                row = db.execute("SELECT key_tag FROM metadata").fetchone()
                if row is None or not hmac.compare_digest(row[0], self.identity("store", "v1")):
                    raise TrafficUnavailable()
        except (OSError, sqlite3.Error):
            raise TrafficUnavailable() from None

    def identity(self, category: str, value: str) -> str:
        return hmac.new(
            self.secret.encode(), f"{category}:{value}".encode(), hashlib.sha256
        ).hexdigest()

    @contextmanager
    def transaction(self, *, prune_expired: bool = True) -> Iterator[sqlite3.Connection]:
        db = None
        try:
            # Never silently recreate a deleted store while a worker is alive.
            db = sqlite3.connect(self.path.as_uri() + "?mode=rw", uri=True, timeout=2)
            if db.execute("PRAGMA journal_mode").fetchone()[0] != "delete":
                raise TrafficUnavailable()
            db.execute("PRAGMA synchronous=EXTRA")
            db.execute("BEGIN IMMEDIATE")
            now = int(self.clock())
            if prune_expired:
                db.execute("DELETE FROM counters WHERE end <= ?", (now,))
            yield db
            db.commit()
        except (OSError, sqlite3.Error):
            raise TrafficUnavailable() from None
        finally:
            if db is not None:
                db.close()  # Rolls back on a denied admission or failed operation.

    def _charge(self, db: sqlite3.Connection, limits: list[tuple[str, int, int]], now: int) -> None:
        for key, limit, seconds in limits:
            end = (now // seconds + 1) * seconds
            row = db.execute(
                "SELECT used FROM counters WHERE key=? AND end=?", (key, end)
            ).fetchone()
            if row and row[0] >= limit:
                raise TrafficRejected(end - now)
            if row is None:
                count = db.execute("SELECT count(*) FROM counters").fetchone()[0]
                if count >= self.settings.traffic_max_rows:
                    raise TrafficUnavailable()
            db.execute(
                "INSERT INTO counters VALUES (?,?,1) ON CONFLICT(key,end) "
                "DO UPDATE SET used=used+1",
                (key, end),
            )

    def inbound(self, subject: str, *, login: bool, ai: bool) -> None:
        s = self.settings
        limits = [
            (
                self.identity("login" if login else "api", subject),
                s.traffic_login_per_minute if login else s.traffic_api_per_minute,
                60,
            )
        ]
        if ai:
            limits.append((self.identity("ai", subject), s.traffic_ai_per_minute, 60))
        with self.transaction() as db:
            self._charge(db, limits, int(self.clock()))

    def reserve_provider(self, subject: str) -> str:
        s = self.settings
        now = int(self.clock())
        identity = self.identity("provider", subject)
        with self.transaction() as db:
            # Only leases inside their window occupy a slot (see module docstring).
            total = db.execute("SELECT count(*) FROM leases WHERE expires > ?", (now,)).fetchone()[
                0
            ]
            owned = db.execute(
                "SELECT count(*) FROM leases WHERE subject=? AND expires > ?", (identity, now)
            ).fetchone()[0]
            if total >= s.provider_concurrency or owned >= s.provider_user_concurrency:
                raise TrafficRejected()
            self._charge(
                db,
                [
                    (self.identity("global", "provider"), s.provider_global_calls_per_day, 86400),
                    (identity, s.provider_user_calls_per_day, 86400),
                ],
                now,
            )
            lease = uuid.uuid4().hex
            db.execute(
                "INSERT INTO leases VALUES (?,?,?,0)",
                (lease, identity, now + s.provider_lease_seconds),
            )
            return lease

    def finish_provider(self, lease: str, *, terminal: bool) -> None:
        with self.transaction() as db:
            if terminal:
                db.execute("DELETE FROM leases WHERE id=?", (lease,))
            else:
                db.execute("UPDATE leases SET uncertain=1 WHERE id=?", (lease,))

    def reconcile(
        self,
        lease: str,
        *,
        provider_confirmed_terminal: bool,
        evidence: TerminalEvidence | None = None,
    ) -> bool:
        """Archive a terminal uncertain lease atomically; never refund call credits.

        Only the explicitly authorized operator command calls this method. The
        audit table is created on that operation, not on application startup.
        Repeated matching evidence returns False; conflicting evidence fails.
        """
        if provider_confirmed_terminal is not True or not isinstance(evidence, TerminalEvidence):
            raise ValueError("Provider termination must be independently confirmed.")
        with self.transaction(prune_expired=False) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS reconciliation_audit ("
                "lease_id TEXT PRIMARY KEY, subject TEXT NOT NULL, expires INTEGER NOT NULL, "
                "uncertain INTEGER NOT NULL, reconciled_at INTEGER NOT NULL, "
                "outcome TEXT NOT NULL, evidence_sha256 TEXT NOT NULL, "
                "provider_reference_tag TEXT NOT NULL, operator_tag TEXT NOT NULL)"
            )
            previous = db.execute(
                "SELECT outcome,evidence_sha256 FROM reconciliation_audit WHERE lease_id=?",
                (lease,),
            ).fetchone()
            if previous:
                if previous != (evidence.outcome, evidence.reference_sha256):
                    raise ValueError("Conflicting reconciliation evidence.")
                return False
            row = db.execute(
                "SELECT subject,expires,uncertain FROM leases WHERE id=?", (lease,)
            ).fetchone()
            if row is None:
                raise ValueError("Unknown lease; no accounting change made.")
            if not row[2] and row[1] > int(self.clock()):
                raise ValueError("Active lease is not eligible for operator reconciliation.")
            db.execute(
                "INSERT INTO reconciliation_audit VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    lease,
                    *row,
                    int(self.clock()),
                    evidence.outcome,
                    evidence.reference_sha256,
                    self.identity("provider_reference", evidence.provider_request_reference),
                    self.identity("operator", evidence.operator),
                ),
            )
            db.execute("DELETE FROM leases WHERE id=?", (lease,))
            return True

    def status(self) -> list[dict[str, object]]:
        """Inspect reservations without pruning counters or changing any lease."""
        try:
            with sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True, timeout=2) as db:
                return [
                    {
                        "lease_id": row[0],
                        "expires_utc_epoch": row[1],
                        "uncertain": bool(row[2]),
                        "expired": row[1] <= int(self.clock()),
                    }
                    for row in db.execute("SELECT id,expires,uncertain FROM leases ORDER BY id")
                ]
        except (OSError, sqlite3.Error):
            raise TrafficUnavailable() from None

    def readiness(self) -> bool:
        """Not ready while an uncertain call may still be running at the provider.

        Read-only: never mutates quota counters or leases. Expired uncertain
        leases no longer hold capacity, so they do not keep the service
        unready forever; ``status()`` still lists them for reconciliation.
        """
        return not any(lease["uncertain"] and not lease["expired"] for lease in self.status())


def enabled(settings: Settings) -> bool:
    if settings.traffic_controls_enabled is False and settings.app_env.value in {
        "production",
        "staging",
    }:
        raise TrafficUnavailable()
    return (
        settings.traffic_controls_enabled
        if settings.traffic_controls_enabled is not None
        else not settings.is_test
    )


@lru_cache(maxsize=1)
def get_traffic_controls() -> TrafficControls | None:
    settings = get_settings()
    return TrafficControls(settings) if enabled(settings) else None
