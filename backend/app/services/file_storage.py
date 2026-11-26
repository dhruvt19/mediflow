"""File storage for patient attachments.

A small, replaceable abstraction over "where the bytes of a patient file
actually live". The application talks only to :class:`FileStorage`;
:class:`LocalFileStorage` is the filesystem implementation used today, and an
object-store implementation can be dropped in later without touching a single
service or endpoint.

Three properties are enforced here rather than being left to callers:

* **Bounded writes.** ``max_bytes`` is checked *while* the stream is consumed,
  so an oversized upload is rejected at the first chunk that breaks the
  ceiling — never after the whole object has been buffered or written.
* **Atomic visibility.** Bytes go to a temporary object and are moved into
  place with ``os.replace`` only once the stream is fully written and fsynced.
  A crash mid-upload can therefore never leave a half-written object that
  looks complete to a later download.
* **No path comes from the client.** The stored name is a fresh UUID plus a
  sanitized extension. The final path is additionally resolved and asserted to
  be inside the storage root, so even a future refactor that reintroduced a
  caller-supplied name could not traverse out of the root.

The content itself is never parsed or interpreted — see
``app.models.patient_file``.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import BinaryIO, Protocol

from app.core.exceptions import FileStorageError, PatientFileTooLargeError

#: How much is read from the stream per iteration. Small enough that an
#: oversized upload is caught almost immediately, large enough that hashing is
#: not dominated by per-call overhead.
CHUNK_SIZE_BYTES = 64 * 1024

#: Directory holding objects that are still being written. Objects here are
#: never visible under their final name, and are safe to sweep on startup.
_INCOMPLETE_DIR_NAME = "incomplete"

#: Two characters per directory level keeps each directory small without
#: needing a database of shard assignments.
_SHARD_LENGTH = 2

#: A stored extension is 1-10 lowercase alphanumerics only. Anything else (a
#: path separator, a NUL, a second dot) is dropped rather than escaped.
_SAFE_EXTENSION_PATTERN = re.compile(r"^[a-z0-9]{1,10}$")


@dataclass(frozen=True)
class StoredObject:
    """What ``store`` knows about an object once its bytes are durable."""

    stored_filename: str
    size_bytes: int
    sha256: str


@dataclass(frozen=True)
class ObjectInfo:
    """A stored or incomplete object as seen by reconciliation (Stage 3)."""

    name: str
    size_bytes: int
    modified_at: datetime


class FileStorage(Protocol):
    """The operations the application needs from a blob store."""

    def store(self, stream: BinaryIO, *, filename: str, max_bytes: int) -> StoredObject:
        """Persist ``stream`` and return its measured identity.

        ``filename`` is the uploader's display name. It is used *only* to pick
        a familiar file extension; it never influences where bytes are written.

        Raises:
            PatientFileTooLargeError: the stream exceeded ``max_bytes``.
            FileStorageError: the backend could not write the object.
        """

    def iter_chunks(self, stored_filename: str) -> Iterator[bytes]:
        """Yield a stored object's bytes in bounded chunks.

        Raises:
            FileStorageError: the object is missing or unreadable.
        """

    def exists(self, stored_filename: str) -> bool:
        """True when the object's bytes are present in the store.

        Lets a caller fail fast with a clear error when the catalog row and
        the stored bytes have drifted apart, instead of starting a response
        that breaks halfway through.
        """

    def delete(self, stored_filename: str) -> None:
        """Remove a stored object.

        Missing objects are not an error: deleting twice must not fail a
        request that already succeeded once.
        """

    def iter_objects(self) -> Iterator[ObjectInfo]:
        """Every complete object in the store (for reconciliation only)."""

    def iter_incomplete(self) -> Iterator[ObjectInfo]:
        """Temporary objects that were never moved into place."""

    def delete_incomplete(self, name: str) -> None:
        """Remove one temporary object. Missing is not an error."""

    def measure(self, stored_filename: str) -> tuple[int, str]:
        """``(size_bytes, sha256)`` of a stored object, read from the store."""


def sanitize_extension(filename: str) -> str:
    """Return the display filename's extension in a form safe to store.

    The result is either ``""`` or ``"."`` plus 1-10 lowercase alphanumerics.
    """

    suffix = Path(filename).suffix.lower().lstrip(".")
    return f".{suffix}" if _SAFE_EXTENSION_PATTERN.fullmatch(suffix) else ""


def iter_file_chunks(stream: BinaryIO, *, chunk_size: int = CHUNK_SIZE_BYTES) -> Iterator[bytes]:
    """Yield ``stream`` in bounded chunks, stopping at end of stream."""

    while True:
        chunk = stream.read(chunk_size)
        if not chunk:
            return
        yield chunk


class LocalFileStorage:
    """``FileStorage`` on the local filesystem.

    Layout: ``<root>/<xx>/<stored_filename>``, where ``xx`` is the first two
    characters of the stored filename. Incomplete writes live under
    ``<root>/<incomplete>/`` until they are moved into place.
    """

    def __init__(self, root: str | Path) -> None:
        self._root = Path(root).resolve()
        self._incomplete_root = self._root / _INCOMPLETE_DIR_NAME

    @property
    def root(self) -> Path:
        return self._root

    def ensure_root(self) -> None:
        """Create the storage root if it does not exist yet.

        Called when the store is built so a misconfigured root fails loudly at
        startup rather than on the first upload.
        """

        try:
            self._incomplete_root.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise FileStorageError() from exc

    def store(self, stream: BinaryIO, *, filename: str, max_bytes: int) -> StoredObject:
        self.ensure_root()
        stored_filename = f"{uuid.uuid4().hex}{sanitize_extension(filename)}"

        digest = hashlib.sha256()
        size_bytes = 0
        temporary_path = self._incomplete_root / f"{uuid.uuid4().hex}.part"

        try:
            with temporary_path.open("wb") as destination:
                for chunk in iter_file_chunks(stream):
                    size_bytes += len(chunk)
                    if size_bytes > max_bytes:
                        raise PatientFileTooLargeError()
                    digest.update(chunk)
                    destination.write(chunk)
                destination.flush()
                os.fsync(destination.fileno())
        except (FileStorageError, PatientFileTooLargeError):
            temporary_path.unlink(missing_ok=True)
            raise
        except OSError as exc:
            temporary_path.unlink(missing_ok=True)
            raise FileStorageError() from exc

        final_path = self._resolve(stored_filename)
        try:
            final_path.parent.mkdir(parents=True, exist_ok=True)
            os.replace(temporary_path, final_path)
        except OSError as exc:
            temporary_path.unlink(missing_ok=True)
            raise FileStorageError() from exc

        return StoredObject(
            stored_filename=stored_filename,
            size_bytes=size_bytes,
            sha256=digest.hexdigest(),
        )

    def iter_chunks(self, stored_filename: str) -> Iterator[bytes]:
        handle = self._open(stored_filename)
        try:
            yield from iter_file_chunks(handle)
        finally:
            handle.close()

    def exists(self, stored_filename: str) -> bool:
        try:
            return self._resolve(stored_filename).is_file()
        except FileStorageError:
            return False

    def delete(self, stored_filename: str) -> None:
        try:
            self._resolve(stored_filename).unlink(missing_ok=True)
        except OSError as exc:
            raise FileStorageError() from exc

    def iter_objects(self) -> Iterator[ObjectInfo]:
        try:
            shards = [
                entry
                for entry in os.scandir(self._root)
                if entry.is_dir() and entry.name != _INCOMPLETE_DIR_NAME
            ]
            for shard in shards:
                for entry in os.scandir(shard.path):
                    if entry.is_file():
                        yield _object_info(entry)
        except FileNotFoundError:
            return
        except OSError as exc:
            raise FileStorageError() from exc

    def iter_incomplete(self) -> Iterator[ObjectInfo]:
        try:
            for entry in os.scandir(self._incomplete_root):
                if entry.is_file():
                    yield _object_info(entry)
        except FileNotFoundError:
            return
        except OSError as exc:
            raise FileStorageError() from exc

    def delete_incomplete(self, name: str) -> None:
        if not name or "/" in name or "\\" in name or not name.endswith(".part"):
            raise FileStorageError()
        try:
            (self._incomplete_root / name).unlink(missing_ok=True)
        except OSError as exc:
            raise FileStorageError() from exc

    def measure(self, stored_filename: str) -> tuple[int, str]:
        digest = hashlib.sha256()
        size_bytes = 0
        for chunk in self.iter_chunks(stored_filename):
            size_bytes += len(chunk)
            digest.update(chunk)
        return size_bytes, digest.hexdigest()

    def clear(self) -> None:
        """Remove every stored object along with the root itself.

        Test-only convenience: nothing in the application calls this, and a
        production deployment removes data through :meth:`delete` so the
        catalog row and the bytes are removed together.
        """

        shutil.rmtree(self._root, ignore_errors=True)

    def _open(self, stored_filename: str) -> BinaryIO:
        try:
            return self._resolve(stored_filename).open("rb")
        except OSError as exc:
            raise FileStorageError() from exc

    def _resolve(self, stored_filename: str) -> Path:
        """Resolve the on-disk path, refusing anything outside the root.

        The stored name is server-generated so this cannot normally reject;
        the check is defense in depth against a future caller passing a path
        fragment, and it turns a traversal attempt into a hard failure.
        """

        if not stored_filename or "/" in stored_filename or "\\" in stored_filename:
            raise FileStorageError()
        candidate = (self._root / stored_filename[:_SHARD_LENGTH] / stored_filename).resolve()
        if candidate.parent.parent != self._root:
            raise FileStorageError()
        return candidate


def _object_info(entry: os.DirEntry[str]) -> ObjectInfo:
    stat = entry.stat()
    return ObjectInfo(
        name=entry.name,
        size_bytes=stat.st_size,
        modified_at=datetime.fromtimestamp(stat.st_mtime, tz=UTC),
    )
