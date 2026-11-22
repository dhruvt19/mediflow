"""Persist conservative release charges before dispatch; failed attempts never refund."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from phase12_e2e.release_limits import ReleaseLimits


class ReleaseLedgerRejected(RuntimeError):
    """Accounting is unavailable, inconsistent or exhausted; dispatch must stop."""


class ReleaseBudgetLedger:
    """Serialize cumulative charges across workers using a stable approved account scope."""

    def __init__(
        self,
        path: Path,
        limits: ReleaseLimits,
        account_scope: str,
        *,
        clock: Callable[[], float] = time.time,
        verified_amendment: dict[str, object] | None = None,
    ) -> None:
        if not account_scope or path.is_symlink():
            raise ReleaseLedgerRejected("An approved account and regular ledger are required")
        self.path = path.resolve()
        self.limits = limits
        self.clock = clock
        configuration = {"scope": account_scope, "limits": asdict(limits)}
        self.identity = hashlib.sha256(
            json.dumps(configuration, sort_keys=True).encode("utf-8")
        ).hexdigest()
        if verified_amendment is not None and not self.path.is_file():
            raise ReleaseLedgerRejected("An amendment requires the retained previous ledger")
        try:
            descriptor = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            created = False
        else:
            os.close(descriptor)
            created = True
        try:
            with self.transaction() as connection:
                if created:
                    connection.execute(
                        "CREATE TABLE budget (identity TEXT PRIMARY KEY, started REAL, "
                        "attempts INTEGER NOT NULL, tokens INTEGER NOT NULL, cost INTEGER NOT NULL)"
                    )
                    connection.execute(
                        "CREATE TABLE attempts (id INTEGER PRIMARY KEY, case_id TEXT, "
                        "tokens INTEGER NOT NULL, cost INTEGER NOT NULL, outcome TEXT NOT NULL)"
                    )
                    connection.execute("INSERT INTO budget VALUES (?,NULL,0,0,0)", (self.identity,))
                    connection.execute("PRAGMA user_version=1")
                if connection.execute("PRAGMA user_version").fetchone()[0] != 1:
                    raise ReleaseLedgerRejected("Unknown release accounting format")
                row = connection.execute("SELECT identity FROM budget").fetchone()
                if row != (self.identity,):
                    if created or verified_amendment is None:
                        raise ReleaseLedgerRejected(
                            "Release accounting scope/configuration changed"
                        )
                    self._apply_verified_amendment(connection, account_scope, verified_amendment)
                elif created and verified_amendment is not None:
                    raise ReleaseLedgerRejected(
                        "An amendment requires the retained previous ledger"
                    )
        except (OSError, sqlite3.Error) as error:
            raise ReleaseLedgerRejected("Release accounting is unavailable") from error

    def _apply_verified_amendment(
        self, connection: sqlite3.Connection, account_scope: str, approval: dict[str, object]
    ) -> None:
        """Renew only an explicitly signed window, preserving counters and original state."""
        from phase12_e2e.release_authorization import (
            SUPPLEMENTAL_CARRY,
            ReleaseAuthorizationRejected,
            limits_from_approval,
        )
        from phase12_e2e.release_limits import ReleaseLimits

        try:
            expected = limits_from_approval(approval)
        except ReleaseAuthorizationRejected as error:
            raise ReleaseLedgerRejected("Invalid verified amendment") from error
        if expected != self.limits or not approval.get("amendment") or not approval.get("nonce"):
            raise ReleaseLedgerRejected("An explicit verified policy amendment is required")
        original = {
            "scope": account_scope,
            "limits": asdict(ReleaseLimits(model=self.limits.model)),
        }
        original_identity = hashlib.sha256(
            json.dumps(original, sort_keys=True).encode()
        ).hexdigest()
        row = connection.execute(
            "SELECT identity,started,attempts,tokens,cost FROM budget"
        ).fetchone()
        if (
            row is None
            or row[0] != original_identity
            or row[1] is None
            or tuple(row[2:]) != tuple(SUPPLEMENTAL_CARRY.values())
            or connection.execute("SELECT count(*) FROM attempts").fetchone()[0] != 18
            or connection.execute(
                "SELECT count(*) FROM attempts WHERE outcome != 'response_received'"
            ).fetchone()[0]
        ):
            raise ReleaseLedgerRejected("Previous charged or uncertain state differs from approval")
        connection.execute(
            "CREATE TABLE IF NOT EXISTS policy_amendments "
            "(nonce TEXT PRIMARY KEY, original_state TEXT NOT NULL, "
            "verified_approval_payload TEXT NOT NULL)"
        )
        connection.execute(
            "INSERT INTO policy_amendments VALUES (?,?,?)",
            (approval["nonce"], json.dumps(row), json.dumps(approval, sort_keys=True)),
        )
        # The original start is archived above. Only the owner-approved time
        # window is renewed; all charged attempts/tokens/cost remain unchanged.
        connection.execute("UPDATE budget SET identity=?,started=NULL", (self.identity,))

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Commit reservations atomically and close connections on every outcome."""
        connection = sqlite3.connect(self.path, timeout=10)
        try:
            connection.execute("PRAGMA synchronous=FULL")
            connection.execute("BEGIN IMMEDIATE")
            yield connection
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()

    def reserve(self, case_id: str | None, tokens: int, cost: int) -> int:
        """Charge before the request and preserve its deadline through process restarts."""
        if tokens <= 0 or cost <= 0:
            raise ReleaseLedgerRejected("Invalid release reservation")
        try:
            with self.transaction() as connection:
                row = connection.execute(
                    "SELECT started,attempts,tokens,cost FROM budget WHERE identity=?",
                    (self.identity,),
                ).fetchone()
                if row is None:
                    raise ReleaseLedgerRejected("Release accounting identity is missing")
                started, attempts, reserved_tokens, reserved_cost = row
                now = self.clock()
                if (
                    (started is not None and not 0 <= now - started < self.limits.deadline_seconds)
                    or attempts >= self.limits.attempts
                    or reserved_tokens + tokens > self.limits.reserved_tokens
                    or reserved_cost + cost > self.limits.cost_microusd
                ):
                    raise ReleaseLedgerRejected("Persistent release budget exhausted")
                cursor = connection.execute(
                    "INSERT INTO attempts(case_id,tokens,cost,outcome) VALUES (?,?,?,?)",
                    (case_id, tokens, cost, "failed_or_uncertain"),
                )
                connection.execute(
                    "UPDATE budget SET started=COALESCE(started,?),attempts=attempts+1,"
                    "tokens=tokens+?,cost=cost+? WHERE identity=?",
                    (now, tokens, cost, self.identity),
                )
                return int(cursor.lastrowid)
        except (OSError, sqlite3.Error) as error:
            raise ReleaseLedgerRejected("Release reservation could not be persisted") from error

    def received(self, reservation: int) -> None:
        """Record a complete response without refunding any conservative reservation."""
        with self.transaction() as connection:
            result = connection.execute(
                "UPDATE attempts SET outcome='response_received' WHERE id=?",
                (reservation,),
            )
            if result.rowcount != 1:
                raise ReleaseLedgerRejected("Unknown release reservation")

    def summary(self) -> dict[str, int]:
        """Return cumulative numerical evidence without credentials or prompts."""
        with self.transaction() as connection:
            row = connection.execute(
                "SELECT attempts,tokens,cost FROM budget WHERE identity=?", (self.identity,)
            ).fetchone()
            if row is None:
                raise ReleaseLedgerRejected("Release accounting identity is missing")
            return dict(zip(("attempts", "reserved_tokens", "reserved_microusd"), row, strict=True))
