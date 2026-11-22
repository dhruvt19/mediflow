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
                    raise ReleaseLedgerRejected("Release accounting scope/configuration changed")
        except (OSError, sqlite3.Error) as error:
            raise ReleaseLedgerRejected("Release accounting is unavailable") from error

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
