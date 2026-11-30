"""The single most important test in Phase 2 (spec Section 15).

Proves the domain mutation and its audit event share ONE database
transaction, so a failure anywhere in that transaction rolls back BOTH —
never a domain mutation that persists with no corresponding audit record,
and never an audit record for a mutation that didn't actually happen.

This is a regression test against a specific class of bug: if
``AuditService.record()`` (or any repository it calls) ever called
``session.commit()`` internally instead of reusing the caller's open
transaction, the audit row would survive the rollback below and this test
would fail.
"""

from __future__ import annotations

import uuid
from datetime import date

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models.audit_event import AuditEvent
from app.models.clinical_document import ClinicalDocument
from app.models.enums import AuditAction, ClinicalDocumentStatus, ClinicalDocumentType, UserRole
from app.models.patient import Patient
from app.repositories.patient_repository import PatientRepository
from app.services.audit_service import AuditService
from tests.raw_factories import make_user


def test_audit_event_and_domain_mutation_roll_back_together(raw_session_factory) -> None:
    session = raw_session_factory()
    admin = make_user(session, role=UserRole.ADMIN)

    patients = PatientRepository(session)
    audit = AuditService(session)

    # 1. The domain mutation — a patient is created (flushed, not committed).
    patient = patients.create(
        first_name="Rollback",
        last_name="Test",
        date_of_birth=date(1990, 1, 1),
        sex="unspecified",
        phone_number="+1-555-0001",
        email=None,
        address=None,
        created_by_id=admin.id,
    )

    # 2. Its audit event, in the SAME session/transaction (flushed, not
    #    committed) — exactly what PatientService.create_patient does.
    audit.record(
        actor_id=admin.id,
        action=AuditAction.PATIENT_CREATED.value,
        entity_type="patient",
        entity_id=patient.id,
        metadata={"fields_updated": ["last_name"]},
    )
    patient_id = patient.id

    # Sanity check: both rows exist WITHIN this still-open transaction —
    # they were flushed to the DB connection, just not committed yet.
    assert session.get(Patient, patient_id) is not None
    audit_rows_before_failure = (
        session.execute(select(AuditEvent).where(AuditEvent.entity_id == patient_id))
        .scalars()
        .all()
    )
    assert len(audit_rows_before_failure) == 1

    # 3. Something ELSE in the same logical operation now fails — a real
    #    FK-violation IntegrityError, standing in for "the domain mutation
    #    failed after the audit event was already written" (Section 15).
    doomed_document = ClinicalDocument(
        encounter_id=uuid.uuid4(),  # does not exist -> FK violation
        document_type=ClinicalDocumentType.SOAP_NOTE,
        status=ClinicalDocumentStatus.DRAFTED,
        content="This insert must fail.",
        version=1,
        authored_by_id=admin.id,
    )
    session.add(doomed_document)
    with pytest.raises(IntegrityError):
        session.flush()

    # 4. This mirrors production: `app.dependencies.db.get_db`'s `finally`
    #    clause tears down the request's session WITHOUT ever calling
    #    commit() when an unhandled exception propagates out of a route.
    session.rollback()
    session.close()

    # 5. From a completely independent connection: neither the patient nor
    #    its audit event may exist. If AuditService (or PatientRepository)
    #    ever called session.commit() internally, one or both rows would
    #    have survived this rollback, and one of these assertions would
    #    catch it.
    verify_session = raw_session_factory()
    assert verify_session.get(Patient, patient_id) is None
    surviving_audit_rows = (
        verify_session.execute(select(AuditEvent).where(AuditEvent.entity_id == patient_id))
        .scalars()
        .all()
    )
    assert surviving_audit_rows == []
