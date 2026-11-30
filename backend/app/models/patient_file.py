"""Patient file attachment persistence model.

Metadata for one uploaded file belonging to a patient's record — a scanned
prescription, a lab report, a consent form, an imaging report. This row is the
authoritative *catalogue* of the attachment; the bytes themselves live outside
the database behind the ``FileStorage`` abstraction (``app.services.file_storage``),
which keeps large binaries out of the transaction log and out of every ORM query.

Two deliberate properties:

* **Integrity.** ``sha256`` and ``size_bytes`` are computed server-side while the
  bytes stream to storage and are recorded on the row. A download can therefore
  be verified against what was uploaded, and a corrupted or truncated store is
  detectable rather than silent.
* **Safety.** Only metadata is ever returned from this table. The stored
  filename is generated server-side from a fresh UUID and is never derived from
  anything the client sent, so a crafted ``filename`` cannot traverse out of the
  storage root. The client-supplied name is kept for display only.

The bytes are never parsed, never interpreted, and never used as a source of
clinical facts — an uploaded document is data, not an instruction.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Enum, ForeignKey, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import PatientFileCategory

_category_type = Enum(
    PatientFileCategory,
    name="patient_file_category",
    native_enum=False,
    length=20,
    create_constraint=True,
    values_callable=lambda enum_cls: [member.value for member in enum_cls],
)


class PatientFile(Base):
    """One file attachment on a patient's record."""

    __tablename__ = "patient_files"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)

    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("patients.id"), nullable=False, index=True
    )
    #: Set when the file belongs to a specific encounter (e.g. the lab report
    #: ordered at that visit). Null for a general chart attachment.
    encounter_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("encounters.id"), nullable=True, index=True
    )

    category: Mapped[PatientFileCategory] = mapped_column(_category_type, nullable=False)
    #: The name the uploader supplied, kept verbatim for display. NEVER used to
    #: build a filesystem path.
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    #: Server-generated storage name (a fresh UUID plus the sanitized
    #: extension). Unique: one stored object is described by at most one row.
    stored_filename: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    #: The content type the uploader declared. Stored as declared; the download
    #: endpoint is the only place it is echoed back to a client.
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    #: Hex-encoded SHA-256 of the stored bytes, computed server-side.
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(String(1000), nullable=True)

    uploaded_by_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid only
        return f"PatientFile(id={self.id!r}, original_filename={self.original_filename!r})"
