"""AUD-024: one patient-access policy, applied identically by every reader.

Policy (decided 27 Nov 2026):

* an **admin** may read any patient;
* a **doctor** may read a patient when they have an assigned encounter **or** a
  non-cancelled appointment with that patient;
* nobody else is told whether the patient exists (404 either way).

History shows every doctor's *finalized* notes (continuity of care); drafts
stay on the authoring encounter, which only its assigned doctor can open.

The matrix below runs each relationship against each patient-scoped read, so a
service that drifts back to a private copy of the rule fails here.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from app.core.exceptions import EncounterNotFoundError, PatientNotFoundError
from app.models.enums import AppointmentStatus, ClinicalDocumentStatus, UserRole
from app.models.user import User
from app.services.billing_service import BillingService
from app.services.clinical_document_service import ClinicalDocumentService
from app.services.counselling_session_service import CounsellingSessionService
from app.services.medication_record_service import MedicationService
from app.services.patient_access import PatientAccessService
from app.services.patient_history_service import PatientHistoryService
from app.services.patient_service import PatientService
from tests.raw_factories import (
    make_appointment,
    make_clinical_document,
    make_encounter,
    make_patient,
    make_user,
)

PatientRead = Callable[[Session, uuid.UUID, User], object]

READS: dict[str, PatientRead] = {
    "patient": lambda s, pid, user: PatientService(s).get_patient(pid, current_user=user),
    "history": lambda s, pid, user: PatientHistoryService(s).get_history(pid, current_user=user),
    "medications": lambda s, pid, user: MedicationService(s).list_medications(
        patient_id=pid, limit=10, offset=0, current_user=user
    ),
    "counselling": lambda s, pid, user: CounsellingSessionService(s).list_sessions(
        patient_id=pid, limit=10, offset=0, current_user=user
    ),
    "invoices": lambda s, pid, user: BillingService(s).list_invoices(
        patient_id=pid, limit=10, offset=0, current_user=user
    ),
}


@dataclass(frozen=True)
class Relationship:
    """How the caller relates to the patient, and what the policy must decide."""

    name: str
    role: UserRole
    encounter: bool = False
    appointment: AppointmentStatus | None = None
    allowed: bool = False


RELATIONSHIPS = (
    Relationship("admin", UserRole.ADMIN, allowed=True),
    Relationship("doctor with assigned encounter", UserRole.DOCTOR, encounter=True, allowed=True),
    Relationship(
        "doctor with scheduled appointment",
        UserRole.DOCTOR,
        appointment=AppointmentStatus.SCHEDULED,
        allowed=True,
    ),
    Relationship(
        "doctor with completed appointment",
        UserRole.DOCTOR,
        appointment=AppointmentStatus.COMPLETED,
        allowed=True,
    ),
    Relationship(
        "doctor with only a cancelled appointment",
        UserRole.DOCTOR,
        appointment=AppointmentStatus.CANCELLED,
    ),
    Relationship("unrelated doctor", UserRole.DOCTOR),
)


def _arrange(
    db_session: Session, admin: User, relationship: Relationship
) -> tuple[uuid.UUID, User]:
    patient = make_patient(db_session, created_by_id=admin.id)
    caller = (
        admin
        if relationship.role is UserRole.ADMIN
        else make_user(db_session, role=UserRole.DOCTOR)
    )
    if relationship.encounter:
        make_encounter(
            db_session, patient_id=patient.id, assigned_doctor_id=caller.id, created_by_id=admin.id
        )
    if relationship.appointment is not None:
        start = datetime.now(UTC) + timedelta(days=30, minutes=uuid.uuid4().int % 10_000)
        make_appointment(
            db_session,
            patient_id=patient.id,
            doctor_id=caller.id,
            created_by_id=admin.id,
            scheduled_start=start,
            scheduled_end=start + timedelta(minutes=20),
            status=relationship.appointment,
        )
    return patient.id, caller


@pytest.mark.parametrize("relationship", RELATIONSHIPS, ids=lambda r: r.name)
@pytest.mark.parametrize("read", sorted(READS), ids=str)
def test_every_patient_read_applies_the_same_policy(
    db_session: Session, admin_user: User, relationship: Relationship, read: str
) -> None:
    patient_id, caller = _arrange(db_session, admin_user, relationship)
    assert (
        PatientAccessService(db_session).may_read(patient_id, current_user=caller)
        is relationship.allowed
    )
    if relationship.allowed:
        READS[read](db_session, patient_id, caller)
    else:
        with pytest.raises(PatientNotFoundError):
            READS[read](db_session, patient_id, caller)


@pytest.mark.parametrize("read", sorted(READS), ids=str)
def test_missing_patient_is_the_same_404_for_everyone(
    db_session: Session, admin_user: User, read: str
) -> None:
    with pytest.raises(PatientNotFoundError):
        READS[read](db_session, uuid.uuid4(), admin_user)


def test_history_shows_other_doctors_finalized_notes_but_never_drafts(
    db_session: Session, admin_user: User
) -> None:
    patient = make_patient(db_session, created_by_id=admin_user.id)
    author = make_user(db_session, role=UserRole.DOCTOR)
    reader = make_user(db_session, role=UserRole.DOCTOR)
    authored_visit = make_encounter(
        db_session, patient_id=patient.id, assigned_doctor_id=author.id, created_by_id=admin_user.id
    )
    finalized = make_clinical_document(
        db_session,
        encounter_id=authored_visit.id,
        authored_by_id=author.id,
        status=ClinicalDocumentStatus.FINALIZED,
    )
    other_visit = make_encounter(
        db_session, patient_id=patient.id, assigned_doctor_id=author.id, created_by_id=admin_user.id
    )
    draft = make_clinical_document(
        db_session, encounter_id=other_visit.id, authored_by_id=author.id
    )
    make_encounter(
        db_session, patient_id=patient.id, assigned_doctor_id=reader.id, created_by_id=admin_user.id
    )

    history = PatientHistoryService(db_session).get_history(patient.id, current_user=reader)
    shown = {
        document.document_id for item in history.prior_encounters for document in item.documents
    }

    assert finalized.id in shown  # continuity of care
    assert draft.id not in shown  # drafts stay with their author
    documents = ClinicalDocumentService(db_session)
    # Another doctor's draft is out of scope: the same 404 as a missing visit.
    with pytest.raises(EncounterNotFoundError):
        documents.get_document(draft.id, current_user=reader)
    assert documents.get_document(draft.id, current_user=author).id == draft.id
