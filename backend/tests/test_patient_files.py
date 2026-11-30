"""Patient file attachment tests: upload, download, deletion, and the
content-type / size / scoping rules."""

from __future__ import annotations

import hashlib
import os
import uuid

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.dependencies.db import get_db
from app.dependencies.services import get_patient_file_service
from app.main import app
from app.models.user import User
from app.services.file_storage import LocalFileStorage
from app.services.patient_file_service import PatientFileService
from tests.conftest import auth_header
from tests.helpers import create_appointment, create_encounter, create_patient, upload_patient_file

_PDF_BYTES = b"%PDF-1.4 synthetic test object"


# --- upload ------------------------------------------------------------------


def test_admin_can_upload_a_patient_file(client: TestClient, admin_user: User) -> None:
    patient = create_patient(client, auth_header(admin_user))

    body = upload_patient_file(
        client, auth_header(admin_user), patient_id=patient["id"], content=_PDF_BYTES
    )

    assert body["original_filename"] == "prescription.pdf"
    assert body["content_type"] == "application/pdf"
    assert body["category"] == "medication"
    assert body["size_bytes"] == len(_PDF_BYTES)
    assert body["sha256"] == hashlib.sha256(_PDF_BYTES).hexdigest()
    assert body["patient_id"] == patient["id"]


def test_internal_storage_name_is_not_exposed(client: TestClient, admin_user: User) -> None:
    """The stored name is an implementation detail of ``FileStorage``; leaking
    it would let a caller probe the storage layout."""

    patient = create_patient(client, auth_header(admin_user))

    body = upload_patient_file(client, auth_header(admin_user), patient_id=patient["id"])

    assert "stored_filename" not in body


def test_filename_with_a_path_cannot_traverse(client: TestClient, admin_user: User) -> None:
    """The client-supplied name is display metadata only. It is kept verbatim
    and never used to build a path."""

    patient = create_patient(client, auth_header(admin_user))

    body = upload_patient_file(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        filename="../../etc/passwd",
        content=b"looks like a document",
        content_type="text/plain",
    )

    assert body["original_filename"] == "../../etc/passwd"

    download = client.get(
        f"/api/v1/patient-files/{body['id']}/content", headers=auth_header(admin_user)
    )
    assert download.status_code == 200
    assert download.content == b"looks like a document"


def test_unsupported_content_type_is_rejected(client: TestClient, admin_user: User) -> None:
    patient = create_patient(client, auth_header(admin_user))

    response = client.post(
        f"/api/v1/patients/{patient['id']}/files",
        headers=auth_header(admin_user),
        files={"file": ("setup.exe", b"MZ", "application/x-msdownload")},
        data={"category": "other", "original_filename": "setup.exe"},
    )

    assert response.status_code == 400
    assert response.json()["error_code"] == "unsupported_file_type"


def test_upload_larger_than_the_limit_is_rejected(client: TestClient, admin_user: User) -> None:
    """The ceiling is enforced while the bytes stream in, so a rejected upload
    never lands on storage."""

    patient = create_patient(client, auth_header(admin_user))
    with _limited_file_service(max_size_bytes=16):
        response = client.post(
            f"/api/v1/patients/{patient['id']}/files",
            headers=auth_header(admin_user),
            files={"file": ("big.pdf", b"x" * 64, "application/pdf")},
            data={"category": "other", "original_filename": "big.pdf"},
        )

    assert response.status_code == 413
    assert response.json()["error_code"] == "patient_file_too_large"


def test_rejected_upload_leaves_no_orphaned_object(client: TestClient, admin_user: User) -> None:
    patient = create_patient(client, auth_header(admin_user))
    with _limited_file_service(max_size_bytes=16) as storage:
        client.post(
            f"/api/v1/patients/{patient['id']}/files",
            headers=auth_header(admin_user),
            files={"file": ("big.pdf", b"x" * 64, "application/pdf")},
            data={"category": "other", "original_filename": "big.pdf"},
        )
        stored = [name for name in _stored_names(storage) if not name.endswith(".part")]

    assert stored == []


def test_encounter_of_another_patient_is_rejected(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    patient_a = create_patient(client, auth_header(admin_user))
    patient_b = create_patient(client, auth_header(admin_user))
    encounter_b = create_encounter(
        client,
        auth_header(admin_user),
        patient_id=patient_b["id"],
        assigned_doctor_id=str(doctor_user.id),
    )

    response = client.post(
        f"/api/v1/patients/{patient_a['id']}/files",
        headers=auth_header(admin_user),
        files={"file": ("report.pdf", _PDF_BYTES, "application/pdf")},
        data={
            "category": "lab_result",
            "original_filename": "report.pdf",
            "encounter_id": encounter_b["id"],
        },
    )

    assert response.status_code == 400
    assert response.json()["error_code"] == "invalid_encounter_reference"


# --- download ----------------------------------------------------------------


def test_download_returns_the_uploaded_bytes(client: TestClient, admin_user: User) -> None:
    patient = create_patient(client, auth_header(admin_user))
    body = upload_patient_file(client, auth_header(admin_user), patient_id=patient["id"])

    download = client.get(
        f"/api/v1/patient-files/{body['id']}/content", headers=auth_header(admin_user)
    )

    assert download.status_code == 200
    assert download.content == _PDF_BYTES
    assert download.headers["content-type"].startswith("application/pdf")
    assert download.headers["x-content-type-options"] == "nosniff"
    assert "attachment;" in download.headers["content-disposition"]


def test_download_survives_a_non_ascii_filename(client: TestClient, admin_user: User) -> None:
    patient = create_patient(client, auth_header(admin_user))
    body = upload_patient_file(
        client, auth_header(admin_user), patient_id=patient["id"], filename="résultats.pdf"
    )

    download = client.get(
        f"/api/v1/patient-files/{body['id']}/content", headers=auth_header(admin_user)
    )

    assert download.status_code == 200
    disposition = download.headers["content-disposition"]
    assert "filename*=UTF-8''r%C3%A9sultats.pdf" in disposition


# --- listing -----------------------------------------------------------------


def test_list_returns_only_that_patients_files(client: TestClient, admin_user: User) -> None:
    patient_a = create_patient(client, auth_header(admin_user))
    patient_b = create_patient(client, auth_header(admin_user))
    upload_patient_file(client, auth_header(admin_user), patient_id=patient_a["id"])
    upload_patient_file(
        client,
        auth_header(admin_user),
        patient_id=patient_b["id"],
        filename="other.pdf",
        category="imaging",
    )

    response = client.get(
        f"/api/v1/patients/{patient_a['id']}/files", headers=auth_header(admin_user)
    )

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["original_filename"] == "prescription.pdf"


def test_list_filters_by_category(client: TestClient, admin_user: User) -> None:
    patient = create_patient(client, auth_header(admin_user))
    upload_patient_file(client, auth_header(admin_user), patient_id=patient["id"])
    upload_patient_file(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        filename="scan.png",
        content=b"\x89PNG",
        content_type="image/png",
        category="imaging",
    )

    response = client.get(
        f"/api/v1/patients/{patient['id']}/files",
        params={"category": "imaging"},
        headers=auth_header(admin_user),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["original_filename"] == "scan.png"


# --- authorization -----------------------------------------------------------


def test_doctor_can_upload_for_a_patient_they_treat(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))
    create_appointment(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        doctor_id=str(doctor_user.id),
    )

    body = upload_patient_file(client, auth_header(doctor_user), patient_id=patient["id"])

    assert body["patient_id"] == patient["id"]


def test_doctor_cannot_upload_for_an_unrelated_patient(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))

    response = client.post(
        f"/api/v1/patients/{patient['id']}/files",
        headers=auth_header(doctor_user),
        files={"file": ("report.pdf", _PDF_BYTES, "application/pdf")},
        data={"category": "other", "original_filename": "report.pdf"},
    )

    assert response.status_code == 404
    assert response.json()["error_code"] == "patient_not_found"


def test_unrelated_doctor_gets_not_found_not_forbidden(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    """An unauthorized id must be indistinguishable from one that does not
    exist — a 403 would confirm the file is real."""

    patient = create_patient(client, auth_header(admin_user))
    body = upload_patient_file(client, auth_header(admin_user), patient_id=patient["id"])

    for path in (
        f"/api/v1/patient-files/{body['id']}",
        f"/api/v1/patient-files/{body['id']}/content",
    ):
        response = client.get(path, headers=auth_header(doctor_user))
        assert response.status_code == 404, path
        assert response.json()["error_code"] == "patient_file_not_found"


def test_only_an_admin_can_delete_a_file(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    """Deleting a clinical attachment is destructive and irreversible."""

    patient = create_patient(client, auth_header(admin_user))
    create_appointment(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        doctor_id=str(doctor_user.id),
    )
    body = upload_patient_file(client, auth_header(admin_user), patient_id=patient["id"])

    denied = client.delete(f"/api/v1/patient-files/{body['id']}", headers=auth_header(doctor_user))
    assert denied.status_code == 403

    allowed = client.delete(f"/api/v1/patient-files/{body['id']}", headers=auth_header(admin_user))
    assert allowed.status_code == 200


def test_deleting_removes_the_row_and_its_bytes(client: TestClient, admin_user: User) -> None:
    patient = create_patient(client, auth_header(admin_user))
    body = upload_patient_file(client, auth_header(admin_user), patient_id=patient["id"])

    storage = LocalFileStorage(os.environ["FILE_STORAGE_ROOT"])
    assert _stored_names(storage), "expected the uploaded object to be on storage"

    response = client.delete(f"/api/v1/patient-files/{body['id']}", headers=auth_header(admin_user))
    assert response.status_code == 200

    assert _stored_names(storage) == []
    gone = client.get(f"/api/v1/patient-files/{body['id']}", headers=auth_header(admin_user))
    assert gone.status_code == 404


def test_an_executable_declared_as_pdf_is_refused(client: TestClient, admin_user: User) -> None:
    """AUD-018: the declared type alone used to decide (201 for an MZ 'PDF')."""

    patient = create_patient(client, auth_header(admin_user))
    response = client.post(
        f"/api/v1/patients/{patient['id']}/files",
        headers=auth_header(admin_user),
        files={
            "file": ("report.pdf", b"MZ\x90\x00\x03\x00\x00\x00" + b"\x00" * 64, "application/pdf")
        },
        data={"category": "other", "original_filename": "report.pdf"},
    )

    assert response.status_code == 400, response.text
    assert response.json()["error_code"] == "unsupported_file_type"
    assert _stored_names(LocalFileStorage(os.environ["FILE_STORAGE_ROOT"])) == []


def test_a_rolled_back_delete_keeps_the_row_and_its_bytes(
    client: TestClient, admin_user: User, db_session: Session
) -> None:
    """AUD-018: bytes are removed only after the row delete commits."""

    from app.core.config import get_settings

    patient = create_patient(client, auth_header(admin_user))
    body = upload_patient_file(client, auth_header(admin_user), patient_id=patient["id"])
    storage = LocalFileStorage(os.environ["FILE_STORAGE_ROOT"])
    before = _stored_names(storage)
    assert before

    service = PatientFileService(
        db_session,
        storage,
        max_size_bytes=get_settings().file_max_size_bytes,
        allowed_content_types=get_settings().file_allowed_content_types,
    )
    service.delete_file(uuid.UUID(body["id"]), current_user=admin_user)
    assert _stored_names(storage) == before  # nothing removed before the commit
    db_session.rollback()

    assert _stored_names(storage) == before
    still_there = client.get(f"/api/v1/patient-files/{body['id']}", headers=auth_header(admin_user))
    assert still_there.status_code == 200


# --- helpers -----------------------------------------------------------------


class _limited_file_service:
    """Install a ``PatientFileService`` with a tiny upload ceiling.

    The ceiling lives in ``Settings``, so a test that needs a small one
    overrides the dependency rather than mutating process-wide configuration
    that every other test also reads.
    """

    def __init__(self, *, max_size_bytes: int) -> None:
        self._max_size_bytes = max_size_bytes
        self._storage: LocalFileStorage | None = None

    def __enter__(self) -> LocalFileStorage:
        self._storage = LocalFileStorage(os.environ["FILE_STORAGE_ROOT"])

        def _factory(db: Session = Depends(get_db)) -> PatientFileService:
            return PatientFileService(
                db,
                self._storage or LocalFileStorage(os.environ["FILE_STORAGE_ROOT"]),
                max_size_bytes=self._max_size_bytes,
                allowed_content_types=["application/pdf", "text/plain"],
            )

        app.dependency_overrides[get_patient_file_service] = _factory
        return self._storage

    def __exit__(self, *exc_info: object) -> None:
        app.dependency_overrides.pop(get_patient_file_service, None)


def _stored_names(storage: LocalFileStorage) -> list[str]:
    """Every object currently visible under the storage root."""

    if not storage.root.exists():
        return []
    names: list[str] = []
    for path in storage.root.rglob("*"):
        if path.is_file() and path.parent != storage.root:
            names.append(path.name)
    return sorted(names)


@pytest.fixture(autouse=True)
def _isolate_storage() -> None:
    """Each test starts from an empty blob store.

    The store is process-wide and survives between tests, so without this a
    test would see objects the previous one left behind.
    """

    LocalFileStorage(os.environ["FILE_STORAGE_ROOT"]).clear()
    return None
