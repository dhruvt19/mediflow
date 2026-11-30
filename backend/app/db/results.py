"""Typed access to what an executed DML statement reports."""

from __future__ import annotations

from typing import Any, cast

from sqlalchemy.engine import CursorResult, Result

__all__ = ["affected_rows"]


def affected_rows(result: Result[Any]) -> int:
    """The number of rows an executed UPDATE or DELETE matched.

    ``Session.execute`` is typed to return ``Result``. Executing a DML
    statement always produces its ``CursorResult`` subclass, which carries
    ``rowcount``.
    """

    return cast(CursorResult[Any], result).rowcount
