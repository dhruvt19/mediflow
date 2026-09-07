"""Entity factories that commit directly against whatever session they are
given — used by concurrency tests that need real, durably-committed rows
visible across independent database connections/transactions (see
``tests.conftest.raw_session_factory``). Not used by ordinary
request/response tests, which go through the HTTP layer via ``client``.
"""

from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy.orm import Session

from app.models.appointment import Appointment
from app.models.clinical_document import ClinicalDocument
from app.models.encounter import Encounter
from app.models.enums import (
    AppointmentStatus,
    ClinicalDocumentStatus,
    ClinicalDocumentType,
    EncounterStatus,
    IntakeValidationStatus,
    UserRole,
)
from app.models.intake_record import IntakeRecord
from app.models.patient import Patient
from app.models.user import User
from app.security.password import hash_password

RAW_TEST_PASSWORD = "StrongPassw0rd!"  # noqa: S105 - test fixture credential


def make_user(
    session: Session, *, role: UserRole, full_name: str = "Race Condition Tester"
) -> User:
    user = User(
        email=f"{role.value}.{uuid.uuid4().hex[:8]}@mediflow.example.com",
        password_hash=hash_password(RAW_TEST_PASSWORD),
        full_name=full_name,
        role=role,
        is_active=True,
    )
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


def make_patient(session: Session, *, created_by_id: uuid.UUID) -> Patient:
    patient = Patient(
        first_name="Race",
        last_name=f"Condition-{uuid.uuid4().hex[:6]}",
        date_of_birth=date(1990, 1, 1),
        sex="unspecified",
        phone_number="+1-555-0000",
        email=None,
        address=None,
        created_by_id=created_by_id,
    )
    session.add(patient)
    session.commit()
    session.refresh(patient)
    return patient


def make_encounter(
    session: Session,
    *,
    patient_id: uuid.UUID,
    assigned_doctor_id: uuid.UUID,
    created_by_id: uuid.UUID,
    status: EncounterStatus = EncounterStatus.SCHEDULED,
) -> Encounter:
    encounter = Encounter(
        patient_id=patient_id,
        assigned_doctor_id=assigned_doctor_id,
        created_by_id=created_by_id,
        reason="Race-condition test encounter",
        status=status,
    )
    session.add(encounter)
    session.commit()
    session.refresh(encounter)
    return encounter


def make_intake_record(
    session: Session,
    *,
    encounter_id: uuid.UUID,
    recorded_by_id: uuid.UUID,
    validation_status: IntakeValidationStatus = IntakeValidationStatus.COMPLETE,
) -> IntakeRecord:
    intake_record = IntakeRecord(
        encounter_id=encounter_id,
        structured_fields={"chief_complaint": "Race-condition test complaint."},
        validation_status=validation_status,
        recorded_by_id=recorded_by_id,
    )
    session.add(intake_record)
    session.commit()
    session.refresh(intake_record)
    return intake_record


def make_clinical_document(
    session: Session,
    *,
    encounter_id: uuid.UUID,
    authored_by_id: uuid.UUID,
    status: ClinicalDocumentStatus = ClinicalDocumentStatus.DRAFTED,
    version: int = 1,
) -> ClinicalDocument:
    document = ClinicalDocument(
        encounter_id=encounter_id,
        document_type=ClinicalDocumentType.SOAP_NOTE,
        status=status,
        content="Initial content for concurrency test.",
        version=version,
        authored_by_id=authored_by_id,
    )
    session.add(document)
    session.commit()
    session.refresh(document)
    return document


def make_appointment(
    session: Session,
    *,
    patient_id: uuid.UUID,
    doctor_id: uuid.UUID,
    created_by_id: uuid.UUID,
    scheduled_start,
    scheduled_end,
    status: AppointmentStatus = AppointmentStatus.SCHEDULED,
    encounter_id: uuid.UUID | None = None,
) -> Appointment:
    appointment = Appointment(
        patient_id=patient_id,
        doctor_id=doctor_id,
        encounter_id=encounter_id,
        scheduled_start=scheduled_start,
        scheduled_end=scheduled_end,
        reason="Race-condition test appointment",
        created_by_id=created_by_id,
        status=status,
    )
    session.add(appointment)
    session.commit()
    session.refresh(appointment)
    return appointment
