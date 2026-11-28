"""Check that an upload's first bytes match its declared content type (AUD-018).

The allow-list used to compare only the *declared* MIME type, so a Windows
executable sent as ``application/pdf`` was accepted. This is still not a malware
scanner - it is a cheap, deterministic signature check on the first bytes.
"""

from __future__ import annotations

#: How much of the upload is inspected.
HEAD_BYTES = 8192

_SIGNATURES: dict[str, tuple[bytes, ...]] = {
    "image/png": (b"\x89PNG",),
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/tiff": (b"II*\x00", b"MM\x00*"),
    # Legacy .doc files are OLE2 compound documents.
    "application/msword": (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",),
    # .docx is a ZIP container.
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": (b"PK\x03\x04",),
}
_TEXT_TYPES = frozenset({"text/plain", "text/csv"})
#: Windows PE, ELF, Mach-O (both byte orders, 32/64-bit) and Java class files.
_EXECUTABLE_PREFIXES = (
    b"MZ",
    b"\x7fELF",
    b"\xfe\xed\xfa\xce",
    b"\xfe\xed\xfa\xcf",
    b"\xce\xfa\xed\xfe",
    b"\xcf\xfa\xed\xfe",
    b"\xca\xfe\xba\xbe",
)


def content_matches_type(head: bytes, content_type: str) -> bool:
    """True when ``head`` (the first bytes) is plausible for ``content_type``."""

    normalized = (content_type or "").split(";")[0].strip().lower()
    if normalized in _TEXT_TYPES:
        # Binary content - executables included - always contains NUL bytes early.
        return b"\x00" not in head
    if head.startswith(_EXECUTABLE_PREFIXES):
        return False
    if normalized == "application/pdf":
        # The PDF header may follow a little leading junk (PDF 1.7, 7.5.2).
        return b"%PDF-" in head[:1024]
    signatures = _SIGNATURES.get(normalized)
    if signatures is None:
        # An operator-added type with no known signature: the allow-list decides.
        return True
    return head.startswith(signatures)
