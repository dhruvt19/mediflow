"""AUD-018: an upload's first bytes must match its declared type. Database-free."""

from __future__ import annotations

import pytest

from app.services.file_signatures import content_matches_type

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@pytest.mark.parametrize(
    ("head", "content_type"),
    [
        (b"%PDF-1.7\n...", "application/pdf"),
        (b"\r\n%PDF-1.4", "application/pdf"),
        (b"\x89PNG\r\n\x1a\n....", "image/png"),
        (b"\xff\xd8\xff\xe0JFIF", "image/jpeg"),
        (b"II*\x00....", "image/tiff"),
        (b"MM\x00*....", "image/tiff"),
        (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1....", "application/msword"),
        (b"PK\x03\x04....", DOCX),
        (b"Patient reports a mild headache.\n", "text/plain"),
        (b"MZ are the patient's initials", "text/plain"),
        (b"date,value\n2026-11-01,5.4\n", "text/csv"),
        (b"%PDF-1.4", "application/pdf; charset=binary"),
    ],
)
def test_genuine_files_are_accepted(head: bytes, content_type: str) -> None:
    assert content_matches_type(head, content_type)


@pytest.mark.parametrize(
    ("head", "content_type"),
    [
        (b"MZ\x90\x00\x03\x00\x00\x00", "application/pdf"),  # the audit's reproduction
        (b"MZ\x90\x00", "image/png"),
        (b"\x7fELF\x02\x01\x01", "application/pdf"),
        (b"MZ\x90\x00\x03\x00", "text/plain"),  # binary: NUL bytes
        (b"plain words", "application/pdf"),
        (b"%PDF-1.4", "image/png"),
        (b"", "application/pdf"),
        (b"\x89PNG", DOCX),
    ],
)
def test_mismatched_or_executable_content_is_refused(head: bytes, content_type: str) -> None:
    assert not content_matches_type(head, content_type)


def test_executables_are_refused_even_for_operator_added_types() -> None:
    assert content_matches_type(b"anything", "application/x-custom")
    assert not content_matches_type(b"MZ\x90\x00", "application/x-custom")
