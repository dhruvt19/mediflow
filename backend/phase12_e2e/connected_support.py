"""Synthetic case helpers; all mutations go through authorized public APIs."""

from __future__ import annotations

import json
import os
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import or_, select

from app.db.base import Base
from app.db.session import SessionLocal
from app.llm.fake import FakeLlmClient
from app.llm.prompts import (
    PROMPT_DOCUMENTATION_DRAFT,
    PROMPT_DOCUMENTATION_REVISION,
    PROMPT_KNOWLEDGE_QUERY,
)
from app.models.audit_event import AuditEvent
from app.models.document_revision import DocumentRevision
from app.orchestration.identifiers import compute_workflow_id
from phase12_e2e.denial_audit import assert_only_denial_audited
from phase12_e2e.storage import DatabaseSnapshot, OwnedRecords, StorageConfig

QUERY = "soap and water after C. difficile contact isolation"
CHUNK = "239d5668-8f00-51d7-8971-4949ac4d03f8"
COMPLAINT = "Synthetic contact-isolation guidance request"
FEEDBACK = "Use the precise source wording and preserve the citation."
PASSWORD = "Synthetic-only-connected-password-12"


def scripted_draft(intake_id: str, attempt: int = 0, *, complaint: str = COMPLAINT) -> str:
    objective = "For C. difficile, wash hands with soap and water after removal."
    if attempt >= 1:
        objective += " Alcohol gel is not sufficient."
    if attempt >= 2:
        objective += " Do not wear the gown in the corridor."
    # SEC-003 correctly suppresses the indeterminate cited SOP prose above.
    # Revisions still make distinct, faithful renderings of the actual intake
    # complaint rather than relying on unchecked policy text to change content.
    # Distinct faithful paraphrases supported by the existing assertion grammar.
    # The source is the intake containing the complaint, not demographics.
    complaint_forms = (
        f"{complaint}.",
        f"The patient reports {complaint}.",
        f"The patient has {complaint}.",
    )
    subjective = complaint_forms[min(attempt, 2)]
    return json.dumps(
        {
            "document_type": "soap_note",
            "sections": [
                {
                    "name": "subjective",
                    "text": subjective,
                    "provenance": "patient_record",
                    "patient_source_ids": [intake_id],
                    "citation_ids": [],
                },
                {
                    "name": "objective",
                    "text": objective,
                    "provenance": "knowledge_evidence",
                    "citation_ids": [CHUNK],
                    "patient_source_ids": [],
                },
                {"name": "assessment", "text": "", "provenance": "clinician_required"},
                {"name": "plan", "text": "", "provenance": "clinician_required"},
            ],
            "claimed_facts": [],
            "missing_information": ["clinical_judgment"],
            "document_insufficient": True,
        }
    )


@dataclass
class SyntheticCase:
    client: TestClient
    records: OwnedRecords
    storage: StorageConfig
    llm: FakeLlmClient
    tag: str = field(default_factory=lambda: uuid.uuid4().hex)
    users: dict[str, dict[str, Any]] = field(default_factory=dict)
    tokens: dict[str, str] = field(default_factory=dict, repr=False)
    ids: dict[str, Any] = field(default_factory=dict)
    evidence: dict[str, Any] = field(default_factory=dict)
    requests: list[dict[str, Any]] = field(default_factory=list)

    def request(
        self,
        method: str,
        path: str,
        *,
        actor: str = "doctor",
        branch: str = "setup",
        payload: dict[str, Any] | None = None,
        expected: int = 200,
        key: str | None = None,
    ) -> dict[str, Any]:
        correlation = f"phase12-{self.tag}-{branch}"
        headers = {"X-Correlation-ID": correlation}
        if actor in self.tokens:
            headers["Authorization"] = f"Bearer {self.tokens[actor]}"
        if key is not None:
            headers["Idempotency-Key"] = key
        response = self.client.request(method, path, json=payload, headers=headers)
        self.requests.append(
            {
                "method": method,
                "path": path,
                "actor": actor,
                "status": response.status_code,
                "correlation_preserved": response.headers.get("X-Correlation-ID") == correlation,
            }
        )
        assert response.headers.get("X-Correlation-ID") == correlation
        assert response.status_code == expected, response.text
        if key is not None and response.status_code < 400:
            self.records.track_idempotency_key(key, f"{method} {path}")
        return response.json()

    def reject(
        self,
        method: str,
        path: str,
        *,
        code: str,
        status: int,
        actor: str = "outsider",
        payload: dict[str, Any] | None = None,
        key: str | None = None,
        allow_limit_audit: bool = False,
    ) -> None:
        before = DatabaseSnapshot.capture(self.storage)
        result = self.request(method, path, actor=actor, payload=payload, expected=status, key=key)
        assert result["error_code"] == code
        # Error responses contain only the established safe error envelope.
        assert set(result) == {"error_code", "message", "correlation_id", "details"}
        assert result["details"] is None
        after = DatabaseSnapshot.capture(self.storage)
        before.assert_preserved(after)
        if allow_limit_audit:
            for table, rows in before.rows.items():
                if table == "public.audit_events":
                    assert len(after.rows[table]) == len(rows) + 1
                else:
                    assert after.rows[table] == rows, f"Rejected request mutated {table}"
        else:
            # Nothing changes except, for a refusal, one access-denial audit row.
            assert_only_denial_audited(before, after)
        self.evidence.setdefault("negative_paths", []).append(
            {
                "path": path,
                "actor": actor,
                "status": status,
                "error_code": code,
                "state_unchanged": True,
                "allowed_limit_audit": allow_limit_audit,
            }
        )

    def authenticate(self) -> None:
        for actor, role in (("admin", "admin"), ("doctor", "doctor"), ("outsider", "doctor")):
            payload = {
                "email": f"synthetic-{actor}-{self.tag}@example.com",
                "password": PASSWORD,
                "full_name": f"Synthetic {actor}",
                "role": role,
            }
            if role == "admin":
                from app.schemas.user import UserCreate, UserPublic
                from app.services.auth_service import AuthService

                with SessionLocal() as session:
                    user = UserPublic.model_validate(
                        AuthService(session).provision_admin(UserCreate(**payload))
                    ).model_dump(mode="json")
            else:
                # AUD-006: the admin (first in this loop) creates the other accounts.
                user = self.request(
                    "POST",
                    "/api/v1/auth/register",
                    actor="admin",
                    expected=201,
                    payload=payload,
                )
            self.records.track("users", user["id"])
            self.users[actor] = user
            response = self.client.post(
                "/api/v1/auth/login", data={"username": user["email"], "password": PASSWORD}
            )
            assert response.status_code == 200
            self.tokens[actor] = response.json()["access_token"]
            me = self.request("GET", "/api/v1/users/me", actor=actor)
            assert me["id"] == user["id"] and me["role"] == role
        self.ids["users"] = {name: user["id"] for name, user in self.users.items()}

    def create_patient(self) -> None:
        patient = self.request(
            "POST",
            "/api/v1/patients",
            actor="admin",
            expected=201,
            payload={
                "first_name": "Synthetic",
                "last_name": f"Connected-{self.tag}",
                "date_of_birth": "1990-01-01",
                "sex": "unspecified",
                "phone_number": f"000-{self.tag[:20]}",
            },
        )
        self.records.track("patients", patient["id"])
        self.ids["patient"] = patient["id"]
        self.evidence["patient_identity_is_synthetic"] = True
        self.llm.responses.update(
            {
                PROMPT_KNOWLEDGE_QUERY: json.dumps({"query": QUERY}),
            }
        )

    def interview(self) -> None:
        view = self.request(
            "POST",
            "/api/v1/patient-intake",
            actor="admin",
            expected=201,
            payload={
                "identity": {
                    "first_name": "Synthetic",
                    "last_name": f"Connected-{self.tag}",
                    "date_of_birth": "1990-01-01",
                    "phone_number": f"000-{self.tag[:20]}",
                },
                "reason_for_visit": COMPLAINT,
                "resolved_patient_id": self.ids["patient"],
            },
        )
        session_id = view["state"]["session_id"]
        self.ids["interview"] = session_id
        self.records.track("patient_intake_sessions", session_id)
        self.reject(
            "POST",
            f"/api/v1/patient-intake/{session_id}/complete",
            actor="admin",
            status=409,
            code="invalid_intake_state",
        )
        self.request(
            "POST",
            f"/api/v1/patient-intake/{session_id}/symptoms",
            actor="admin",
            payload={
                "chief_concern": COMPLAINT,
                "symptoms": [
                    {
                        "name": "synthetic guidance request",
                        "description": COMPLAINT,
                        "onset": "today",
                        "duration": "one day",
                        "severity": None,
                        "patient_stated_associated_symptoms": [],
                        "patient_stated_concerns": [],
                    }
                ],
            },
        )
        for _ in range(16):
            view = self.request(
                "POST", f"/api/v1/patient-intake/{session_id}/next-question", actor="admin"
            )
            question = view["state"]["current_question"]
            if question is None:
                break
            self.request(
                "POST",
                f"/api/v1/patient-intake/{session_id}/answers",
                actor="admin",
                payload={"answer": {"question_id": question["question_id"], "answer_text": "No."}},
            )
        else:
            raise AssertionError("Deterministic interview did not terminate")
        completed = self.request(
            "POST", f"/api/v1/patient-intake/{session_id}/complete", actor="admin"
        )
        assert (
            completed["status"] == "completed"
            and completed["state"]["patient_id"] == self.ids["patient"]
        )
        self.evidence["interview_encounter_id"] = completed["state"]["encounter_id"]
        self.evidence["completed_interview_known_fields"] = sorted(
            completed["state"]["known_information"]
        )

    def encounter(self, branch: str) -> dict[str, str]:
        encounter = self.request(
            "POST",
            "/api/v1/encounters",
            actor="admin",
            expected=201,
            branch=branch,
            payload={
                "patient_id": self.ids["patient"],
                "assigned_doctor_id": self.users["doctor"]["id"],
                "reason": COMPLAINT,
            },
        )
        self.records.track("encounters", encounter["id"])
        self.ids.setdefault("encounters", {})[branch] = encounter["id"]
        self.request(
            "PATCH",
            f"/api/v1/encounters/{encounter['id']}/status",
            branch=branch,
            payload={"status": "in_progress"},
        )
        if "interview" not in self.ids:
            self.interview()
        # Supported administrative transfer of completed interview data into the
        # encounter IntakeRecord; the interview itself has no linking endpoint.
        completed = self.request(
            "GET", f"/api/v1/patient-intake/{self.ids['interview']}", actor="admin"
        )
        fields = {
            "chief_complaint": completed["state"]["known_information"]["chief_concern"],
            "interview_session_id": self.ids["interview"],
            "history": "Synthetic case only",
        }
        intake = self.request(
            "POST",
            f"/api/v1/encounters/{encounter['id']}/intake-records",
            actor="admin",
            expected=201,
            payload={"structured_fields": fields},
            branch=branch,
        )
        self.records.track("intake_records", intake["id"])
        assert intake["encounter_id"] == encounter["id"]
        assert intake["recorded_by_id"] == self.users["admin"]["id"]
        assert intake["validation_status"] == "complete"
        self.ids.setdefault("intakes", {})[branch] = intake["id"]
        return {"encounter_id": encounter["id"], "intake_id": intake["id"]}

    def revisions(self, workflow_id: str) -> list[dict[str, Any]]:
        response = self.request("GET", f"/api/v1/workflows/{workflow_id}/revisions")
        for revision in response["items"]:
            self.records.track("document_revisions", revision["id"])
        return sorted(response["items"], key=lambda row: row["generation_attempt"], reverse=True)

    def start(self, branch: str, subject: dict[str, str]) -> dict[str, Any]:
        intake_id = self.ids["intakes"][branch]
        intake = self.request(
            "GET",
            f"/api/v1/encounters/{subject['encounter_id']}/intake-records/{intake_id}",
            branch=branch,
        )
        complaint = str(intake["structured_fields"]["chief_complaint"])
        self.llm.responses[PROMPT_DOCUMENTATION_DRAFT] = scripted_draft(
            intake_id, complaint=complaint
        )
        if branch == "regeneration":
            self.llm.queue(
                PROMPT_DOCUMENTATION_REVISION,
                scripted_draft(intake_id, 1, complaint=complaint),
                scripted_draft(intake_id, 2, complaint=complaint),
            )
        result = self.request(
            "POST",
            "/api/v1/workflows",
            branch=branch,
            expected=201,
            payload={"encounter_id": subject["encounter_id"]},
        )
        self.ids.setdefault("workflows", {})[branch] = result["workflow_id"]
        self.revisions(result["workflow_id"])
        assert result["workflow_id"] == str(compute_workflow_id(uuid.UUID(subject["encounter_id"])))
        assert result["status"] == "waiting_for_human_review"
        return result

    def approve_and_finalize(self, branch: str, workflow_id: str) -> dict[str, Any]:
        approved_revision = self.revisions(workflow_id)[0]
        approved = self.request(
            "POST",
            f"/api/v1/workflows/{workflow_id}/resume",
            branch=branch,
            payload={
                "decision": "approve",
                "expected_regeneration_attempt": approved_revision["generation_attempt"],
            },
        )
        assert approved["status"] == "completed"
        state = self.client.app.state.graph_runtime.get_state(workflow_id=uuid.UUID(workflow_id))
        assert state.values["human_review_decision"] == "approve"
        document_id = approved["clinical_document_id"]
        self.records.track("clinical_documents", document_id)
        self.ids.setdefault("documents", {})[branch] = document_id
        document = self.request("GET", f"/api/v1/clinical-documents/{document_id}", branch=branch)
        assert (
            document["content"] == approved_revision["content"] and document["status"] == "drafted"
        )
        from app.services.records_retrieval_service import RealRecordsRetrievalService

        assert RealRecordsRetrievalService().retrieve(state.values)["clinical_documents"] == []
        self.reject(
            "POST",
            f"/api/v1/clinical-documents/{document_id}/finalize",
            actor="doctor",
            payload={"version": document["version"]},
            status=409,
            code="invalid_state_transition",
        )
        self.reject(
            "POST",
            f"/api/v1/clinical-documents/{document_id}/finalize",
            actor="outsider",
            payload={"version": document["version"]},
            status=404,
            code="encounter_not_found",
        )
        submitted = self.request(
            "POST",
            f"/api/v1/clinical-documents/{document_id}/submit",
            branch=branch,
            payload={"version": document["version"]},
        )
        final = self.request(
            "POST",
            f"/api/v1/clinical-documents/{document_id}/finalize",
            branch=branch,
            payload={"version": submitted["version"]},
        )
        assert (
            final["status"] == "finalized" and final["reviewed_by_id"] == self.users["doctor"]["id"]
        )
        assert final["content"] == approved_revision["content"]
        with SessionLocal() as session:
            from sqlalchemy import func

            from app.models.clinical_document import ClinicalDocument

            revision = session.get(DocumentRevision, uuid.UUID(approved_revision["id"]))
            assert revision.clinical_document_id == uuid.UUID(document_id)
            assert (
                session.scalar(
                    select(func.count())
                    .select_from(ClinicalDocument)
                    .where(ClinicalDocument.encounter_id == uuid.UUID(final["encounter_id"]))
                )
                == 1
            )
        return final

    def collect_owned_children(self) -> None:
        """Register API-generated child IDs by already-owned encounter/workflow scope.

        Also runs on failure, so committed writes preceding a failed assertion
        remain eligible for the ordinary fixture teardown.
        """
        encounters = {uuid.UUID(value) for value in self.ids.get("encounters", {}).values()}
        workflows = {compute_workflow_id(value) for value in encounters}
        with SessionLocal() as session:
            for table in Base.metadata.sorted_tables:
                conditions = []
                if "encounter_id" in table.c and encounters:
                    conditions.append(table.c.encounter_id.in_(encounters))
                if "workflow_id" in table.c and workflows:
                    conditions.append(table.c.workflow_id.in_(workflows))
                if not conditions or table.name == "audit_events":
                    continue
                for identifier in session.scalars(select(table.c.id).where(or_(*conditions))):
                    self.records.track(table.name, identifier)

    def audit_rows(self) -> list[AuditEvent]:
        actor_ids = [uuid.UUID(user["id"]) for user in self.users.values()]
        with SessionLocal() as session:
            return list(
                session.scalars(select(AuditEvent).where(AuditEvent.actor_id.in_(actor_ids)))
            )

    def save(self, fake_clients: list[FakeLlmClient]) -> None:
        calls = [call for client in fake_clients for call in client.calls]
        report = {
            "llm_mode": "FakeLlmClient / test seam",
            "live_provider_executions": 0,
            "fake_llm_executions": len(calls),
            "workflow_fake_executions": len(self.llm.calls),
            "llm_prompt_versions": [call.prompt_version for call in calls],
            "ids": self.ids,
            "owned_record_ids": {
                table: sorted(str(identifier) for identifier in identifiers)
                for table, identifiers in self.records.owned.items()
            },
            "retained_record_ids": {
                table: sorted(str(identifier) for identifier in identifiers)
                for table, identifiers in self.records.retained.items()
            },
            "requests": self.requests,
            "evidence": self.evidence,
            "audit": [
                {
                    "id": str(row.id),
                    "actor_id": str(row.actor_id),
                    "action": row.action,
                    "entity_id": str(row.entity_id),
                    "entity_type": row.entity_type,
                    "created_at": row.created_at.isoformat(),
                    "metadata_keys": sorted(row.event_metadata),
                }
                for row in self.audit_rows()
            ],
        }
        (Path(os.environ["PHASE12_EVIDENCE_DIR"]) / "connected-evidence.json").write_text(
            json.dumps(report, indent=2)
        )
