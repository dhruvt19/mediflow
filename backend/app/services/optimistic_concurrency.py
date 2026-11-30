"""Optimistic concurrency for editable patient records (AUD-050).

Two layers, both mapped to the same ``409 concurrent_modification``:

1. **Expected version.** An edit carries the ``version`` the client read. If
   the record has moved on since - someone else saved in between - the edit is
   refused instead of silently overwriting their change (the classic "two
   people had the form open" lost update).
2. **Version column.** The models declare ``version_id_col``, so SQLAlchemy
   issues ``UPDATE ... WHERE id = :id AND version = :read_version`` and bumps
   the version. A concurrent writer that slips between the check and the write
   makes that UPDATE match no row, which SQLAlchemy reports as
   ``StaleDataError``; :func:`versioned_write` turns it into the same 409.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Protocol

from sqlalchemy.orm.exc import StaleDataError

from app.core.exceptions import ConcurrentModificationError


class Versioned(Protocol):
    version: int


def require_expected_version(record: Versioned, expected_version: int) -> None:
    """Refuse an edit made against a version that is no longer current."""

    if record.version != expected_version:
        raise ConcurrentModificationError()


@contextmanager
def versioned_write() -> Iterator[None]:
    """Translate a lost race on the version column into a 409."""

    try:
        yield
    except StaleDataError as exc:
        raise ConcurrentModificationError() from exc
