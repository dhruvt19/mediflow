/**
 * GENERATED FILE - do not edit. Regenerate with `npm run contract:generate`.
 *
 * TypeScript view of the backend OpenAPI document in ./api-schema.json,
 * produced by openapi-typescript. lib/contract-checks.ts compares the
 * hand-written UI types in lib/types.ts against it (AUD-031).
 */

export interface paths {
    "/api/v1/admin/ping": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Admin Ping */
        get: operations["admin_ping_api_v1_admin_ping_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/appointments": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Appointments */
        get: operations["list_appointments_api_v1_appointments_get"];
        put?: never;
        /** Create Appointment */
        post: operations["create_appointment_api_v1_appointments_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/appointments/{appointment_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Appointment */
        get: operations["get_appointment_api_v1_appointments__appointment_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/appointments/{appointment_id}/status": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Update Appointment Status */
        patch: operations["update_appointment_status_api_v1_appointments__appointment_id__status_patch"];
        trace?: never;
    };
    "/api/v1/audit-events": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Audit Events */
        get: operations["list_audit_events_api_v1_audit_events_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/audit-events/export": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Export Audit Events
         * @description Download the matching audit events as CSV (default) or JSON.
         *
         *     Same filters and newest-first ordering as the list endpoint, capped at
         *     ``AUDIT_EXPORT_ROW_CAP`` rows; ``X-Audit-Export-Truncated`` (and the JSON
         *     envelope's ``truncated``) say whether the cap cut the result short. The
         *     export event is committed before the file is returned: if it cannot be
         *     recorded, nothing is exported.
         */
        get: operations["export_audit_events_api_v1_audit_events_export_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/login": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Login
         * @description Authenticate with email (as ``username``) and password.
         *
         *     Returns a JWT access token scoped to the user's role. The new-password
         *     policy is never applied here, so existing passwords keep working.
         */
        post: operations["login_api_v1_auth_login_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/logout": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Logout
         * @description Revoke the presented access token server-side (AUD-041).
         *
         *     Clearing the browser cookie alone left the token valid until it expired;
         *     after this call the same token is refused everywhere.
         */
        post: operations["logout_api_v1_auth_logout_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/logout-all": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Logout Everywhere
         * @description Revoke every access token of the signed-in user, on every device.
         */
        post: operations["logout_everywhere_api_v1_auth_logout_all_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/oidc/exchange": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Exchange Oidc Id Token
         * @description Exchange an identity-provider ID token for a session (single sign-on, AUD-038).
         *
         *     The BFF calls this after its Authorization Code + PKCE flow, with the ID
         *     token and the nonce it generated. The response is the same session as
         *     password login. 404 while ``OIDC_ENABLED`` is off. Accounts are never
         *     created here: the token must match an administrator-created account.
         */
        post: operations["exchange_oidc_id_token_api_v1_auth_oidc_exchange_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/register": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Register
         * @description Create a doctor or administrator account. Administrators only (AUD-006).
         *
         *     No token returns 401 and a non-admin token returns 403. Both happen
         *     before the payload is validated against the schema, so anonymous callers
         *     learn nothing about the password policy. The first administrator is
         *     created with ``python -m app.provision_admin``.
         */
        post: operations["register_api_v1_auth_register_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/clinical-documents": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List Clinical Documents Scoped
         * @description Cross-encounter document list — the review queue.
         *
         *     Doctors receive only documents on encounters assigned to them; admins
         *     receive all. Ordered longest-waiting first (``updated_at ASC``) so the
         *     queue drains FIFO. Read-only: no audit event, matching every other
         *     list endpoint.
         */
        get: operations["list_clinical_documents_scoped_api_v1_clinical_documents_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/clinical-documents/{document_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Clinical Document */
        get: operations["get_clinical_document_api_v1_clinical_documents__document_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Update Clinical Document */
        patch: operations["update_clinical_document_api_v1_clinical_documents__document_id__patch"];
        trace?: never;
    };
    "/api/v1/clinical-documents/{document_id}/finalize": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Finalize Clinical Document */
        post: operations["finalize_clinical_document_api_v1_clinical_documents__document_id__finalize_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/clinical-documents/{document_id}/reject": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Reject Clinical Document */
        post: operations["reject_clinical_document_api_v1_clinical_documents__document_id__reject_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/clinical-documents/{document_id}/reopen": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Reopen Clinical Document */
        post: operations["reopen_clinical_document_api_v1_clinical_documents__document_id__reopen_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/clinical-documents/{document_id}/submit": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Submit Clinical Document */
        post: operations["submit_clinical_document_api_v1_clinical_documents__document_id__submit_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/clinical-proposals": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List Proposals
         * @description One patient's proposals, optionally narrowed by encounter or status.
         *
         *     Authorization is per patient and happens before the query; the repository
         *     filters in SQL so unauthorized rows are never read into the process.
         */
        get: operations["list_proposals_api_v1_clinical_proposals_get"];
        put?: never;
        /**
         * Generate Proposals
         * @description Generate workflow/review proposals for one patient.
         *
         *     The LLM is an untrusted advisor: its output is parsed, validated and
         *     grounded by application code before anything is persisted, and a safety
         *     violation fails the whole generation. Nothing here can mutate patient,
         *     encounter or clinical-document state.
         */
        post: operations["generate_proposals_api_v1_clinical_proposals_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/clinical-proposals/{proposal_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Proposal */
        get: operations["get_proposal_api_v1_clinical_proposals__proposal_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/clinical-proposals/{proposal_id}/decision": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Decide On Proposal
         * @description Record one clinician decision on one proposal version.
         */
        post: operations["decide_on_proposal_api_v1_clinical_proposals__proposal_id__decision_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/clinical-proposals/{proposal_id}/decisions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Proposal Decisions */
        get: operations["list_proposal_decisions_api_v1_clinical_proposals__proposal_id__decisions_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/communication-drafts": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Communication Drafts */
        get: operations["list_communication_drafts_api_v1_communication_drafts_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/communication-drafts/{draft_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Communication Draft */
        get: operations["get_communication_draft_api_v1_communication_drafts__draft_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/counselling-sessions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Counselling Sessions */
        get: operations["list_counselling_sessions_api_v1_counselling_sessions_get"];
        put?: never;
        /** Record Counselling Session */
        post: operations["record_counselling_session_api_v1_counselling_sessions_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/counselling-sessions/{session_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Counselling Session */
        get: operations["get_counselling_session_api_v1_counselling_sessions__session_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Update Counselling Session */
        patch: operations["update_counselling_session_api_v1_counselling_sessions__session_id__patch"];
        trace?: never;
    };
    "/api/v1/doctor/ping": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Doctor Ping */
        get: operations["doctor_ping_api_v1_doctor_ping_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/encounters": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Encounters */
        get: operations["list_encounters_api_v1_encounters_get"];
        put?: never;
        /** Create Encounter */
        post: operations["create_encounter_api_v1_encounters_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/encounters/{encounter_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Encounter */
        get: operations["get_encounter_api_v1_encounters__encounter_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/encounters/{encounter_id}/clinical-documents": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Clinical Documents */
        get: operations["list_clinical_documents_api_v1_encounters__encounter_id__clinical_documents_get"];
        put?: never;
        /** Create Clinical Document */
        post: operations["create_clinical_document_api_v1_encounters__encounter_id__clinical_documents_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/encounters/{encounter_id}/intake-records": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Intake Records */
        get: operations["list_intake_records_api_v1_encounters__encounter_id__intake_records_get"];
        put?: never;
        /** Create Intake Record */
        post: operations["create_intake_record_api_v1_encounters__encounter_id__intake_records_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/encounters/{encounter_id}/intake-records/{intake_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Intake Record */
        get: operations["get_intake_record_api_v1_encounters__encounter_id__intake_records__intake_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Update Intake Record */
        patch: operations["update_intake_record_api_v1_encounters__encounter_id__intake_records__intake_id__patch"];
        trace?: never;
    };
    "/api/v1/encounters/{encounter_id}/status": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Update Encounter Status */
        patch: operations["update_encounter_status_api_v1_encounters__encounter_id__status_patch"];
        trace?: never;
    };
    "/api/v1/encounters/{encounter_id}/workflow": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Encounter Workflow
         * @description Read the orchestration workflow belonging to this encounter.
         *
         *     One encounter maps to exactly one workflow (the id is derived
         *     deterministically from the encounter id — see
         *     ``app.orchestration.identifiers``), so the encounter id is the natural
         *     lookup key for clients that hold an encounter, not a workflow id.
         *     404 covers "not started", "doesn't exist", and "not yours" alike.
         */
        get: operations["get_encounter_workflow_api_v1_encounters__encounter_id__workflow_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/health": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Health Check
         * @description Report basic liveness information about the running application.
         */
        get: operations["health_check_api_v1_health_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/invoices": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Invoices */
        get: operations["list_invoices_api_v1_invoices_get"];
        put?: never;
        /** Create Invoice */
        post: operations["create_invoice_api_v1_invoices_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/invoices/{invoice_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Invoice */
        get: operations["get_invoice_api_v1_invoices__invoice_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/invoices/{invoice_id}/issue": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Issue Invoice */
        post: operations["issue_invoice_api_v1_invoices__invoice_id__issue_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/invoices/{invoice_id}/lines": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Invoice Lines */
        get: operations["list_invoice_lines_api_v1_invoices__invoice_id__lines_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/invoices/{invoice_id}/payments": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Invoice Payments */
        get: operations["list_invoice_payments_api_v1_invoices__invoice_id__payments_get"];
        put?: never;
        /** Post Payment */
        post: operations["post_payment_api_v1_invoices__invoice_id__payments_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/invoices/{invoice_id}/void": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Void Invoice */
        post: operations["void_invoice_api_v1_invoices__invoice_id__void_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/knowledge/health": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Knowledge Health
         * @description Qdrant/Elasticsearch health. Independent of ``GET /api/v1/health``.
         *
         *     Everyone gets the overall ``ok``/``degraded`` status (probes rely on it);
         *     per-backend detail is only for the metrics scraper or an administrator
         *     (AUD-028), since it describes the infrastructure.
         */
        get: operations["knowledge_health_api_v1_knowledge_health_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/knowledge/retrieve": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Retrieve Knowledge
         * @description Hybrid knowledge retrieval over the synthetic hospital corpus.
         */
        post: operations["retrieve_knowledge_api_v1_knowledge_retrieve_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/medication-records": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Medications */
        get: operations["list_medications_api_v1_medication_records_get"];
        put?: never;
        /** Record Medication */
        post: operations["record_medication_api_v1_medication_records_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/medication-records/{record_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Medication */
        get: operations["get_medication_api_v1_medication_records__record_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Update Medication */
        patch: operations["update_medication_api_v1_medication_records__record_id__patch"];
        trace?: never;
    };
    "/api/v1/metrics": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Process Metrics
         * @description This process's counters as JSON (not a cluster total). Scraper token or admin.
         */
        get: operations["process_metrics_api_v1_metrics_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/metrics/prometheus": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Prometheus Metrics
         * @description This process's metrics in Prometheus text format 0.0.4, with histograms.
         */
        get: operations["prometheus_metrics_api_v1_metrics_prometheus_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/patient-files/{file_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Patient File */
        get: operations["get_patient_file_api_v1_patient_files__file_id__get"];
        put?: never;
        post?: never;
        /** Delete Patient File */
        delete: operations["delete_patient_file_api_v1_patient_files__file_id__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/patient-files/{file_id}/content": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Download Patient File
         * @description Stream a file's bytes.
         *
         *     A download is a *read* with no mutation to be atomic with, and the access
         *     record must survive the request rather than be rolled back when the
         *     session closes. ``record_read`` therefore writes and commits the
         *     ``patient_file.downloaded`` event before the stream opens (if it fails, no
         *     byte is sent), and everything read off the ORM row is captured first so the
         *     commit cannot expire it mid-response.
         */
        get: operations["download_patient_file_api_v1_patient_files__file_id__content_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/patient-intake": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Start Intake */
        post: operations["start_intake_api_v1_patient_intake_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/patient-intake/identify": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Identify Patient */
        post: operations["identify_patient_api_v1_patient_intake_identify_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/patient-intake/{session_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Intake State */
        get: operations["get_intake_state_api_v1_patient_intake__session_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/patient-intake/{session_id}/abandon": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Abandon Intake */
        post: operations["abandon_intake_api_v1_patient_intake__session_id__abandon_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/patient-intake/{session_id}/answers": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Submit Answer */
        post: operations["submit_answer_api_v1_patient_intake__session_id__answers_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/patient-intake/{session_id}/complete": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Complete Intake */
        post: operations["complete_intake_api_v1_patient_intake__session_id__complete_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/patient-intake/{session_id}/decline": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Decline Question */
        post: operations["decline_question_api_v1_patient_intake__session_id__decline_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/patient-intake/{session_id}/demographics": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Submit Demographics */
        post: operations["submit_demographics_api_v1_patient_intake__session_id__demographics_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/patient-intake/{session_id}/history": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Patient History
         * @description Bounded, provenance-bearing history.
         *
         *     The bounds used are echoed on the response (``encounter_limit``,
         *     ``document_limit_per_encounter``, ``encounters_truncated``), so a caller can
         *     always tell a complete history from a bounded one.
         */
        get: operations["get_patient_history_api_v1_patient_intake__session_id__history_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/patient-intake/{session_id}/next-question": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Request Next Question */
        post: operations["request_next_question_api_v1_patient_intake__session_id__next_question_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/patient-intake/{session_id}/symptoms": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Submit Symptoms */
        post: operations["submit_symptoms_api_v1_patient_intake__session_id__symptoms_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/patient-intake/{session_id}/transfer-to-encounter": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Transfer Intake To Encounter
         * @description Explicitly copy a completed interview into encounter intake.
         *
         *     Completing the interview never creates an IntakeRecord. This request is
         *     the only supported transfer path.
         */
        post: operations["transfer_intake_to_encounter_api_v1_patient_intake__session_id__transfer_to_encounter_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/patient-tasks": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Patient Tasks */
        get: operations["list_patient_tasks_api_v1_patient_tasks_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/patient-tasks/{task_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Patient Task */
        get: operations["get_patient_task_api_v1_patient_tasks__task_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/patients": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Patients */
        get: operations["list_patients_api_v1_patients_get"];
        put?: never;
        /** Create Patient */
        post: operations["create_patient_api_v1_patients_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/patients/names": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List Patient Names
         * @description Names for the rows of one page, in one request (AUD-044).
         *
         *     Returns only patients the caller may read; unknown and out-of-scope ids
         *     are silently absent. Each patient shown is access-audited, as a per-row
         *     ``GET /patients/{id}`` was, but in one batched insert.
         */
        get: operations["list_patient_names_api_v1_patients_names_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/patients/{patient_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Patient */
        get: operations["get_patient_api_v1_patients__patient_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Update Patient */
        patch: operations["update_patient_api_v1_patients__patient_id__patch"];
        trace?: never;
    };
    "/api/v1/patients/{patient_id}/files": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Patient Files */
        get: operations["list_patient_files_api_v1_patients__patient_id__files_get"];
        put?: never;
        /** Upload Patient File */
        post: operations["upload_patient_file_api_v1_patients__patient_id__files_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/pre-visit-summaries": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Pre Visit Summaries */
        get: operations["list_pre_visit_summaries_api_v1_pre_visit_summaries_get"];
        put?: never;
        /**
         * Create Pre Visit Summary
         * @description Generate one pre-visit summary.
         *
         *     When the caller names an intake session its state is used **read-only** to
         *     derive information gaps (which fields were asked, declined or unavailable).
         */
        post: operations["create_pre_visit_summary_api_v1_pre_visit_summaries_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/pre-visit-summaries/{summary_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Pre Visit Summary */
        get: operations["get_pre_visit_summary_api_v1_pre_visit_summaries__summary_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/ready": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Usage Readiness */
        get: operations["usage_readiness_api_v1_ready_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/users": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List Users
         * @description Admin-only directory listing (active users only), e.g. to populate a
         *     doctor-selection dropdown when creating an encounter or appointment.
         */
        get: operations["list_users_api_v1_users_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/users/me": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Read Current User
         * @description Return the profile of the currently authenticated user.
         */
        get: operations["read_current_user_api_v1_users_me_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/workflows": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Start Workflow
         * @description Start a new Phase 3 workflow for an existing, authorized encounter.
         *
         *     Reuses the existing Phase 2 ``Idempotency-Key`` mechanism (spec
         *     Section 32): retrying a start request with the same key returns the
         *     original response rather than starting a second, logically identical
         *     workflow.
         */
        post: operations["start_workflow_api_v1_workflows_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/workflows/{workflow_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Workflow */
        get: operations["get_workflow_api_v1_workflows__workflow_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/workflows/{workflow_id}/actions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Workflow Actions */
        get: operations["list_workflow_actions_api_v1_workflows__workflow_id__actions_get"];
        put?: never;
        /** Execute Workflow Action */
        post: operations["execute_workflow_action_api_v1_workflows__workflow_id__actions_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/workflows/{workflow_id}/reconcile": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Reconcile Workflow
         * @description Repair domain rows the workflow's checkpoint implies but are missing (BE-17).
         *
         *     GET never writes; when it reports ``needs_reconciliation`` the client
         *     calls this. Idempotent by construction (a second call finds nothing to
         *     repair) and optionally by ``Idempotency-Key``.
         */
        post: operations["reconcile_workflow_api_v1_workflows__workflow_id__reconcile_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/workflows/{workflow_id}/resume": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Resume Workflow
         * @description Resume a workflow paused for human review.
         *
         *     Approve and reject-to-terminate consume the LangGraph interrupt.
         *     Reject-to-regenerate does not: it regenerates in the application
         *     layer and leaves the interrupt in place. Concurrent resumes are
         *     serialized by the existing Postgres advisory lock. Optional
         *     ``Idempotency-Key`` replays an already-processed identical request.
         */
        post: operations["resume_workflow_api_v1_workflows__workflow_id__resume_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/workflows/{workflow_id}/revisions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Workflow Revisions */
        get: operations["list_workflow_revisions_api_v1_workflows__workflow_id__revisions_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
}
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
        /**
         * AlternativeSlot
         * @description A free slot suggested after a conflicting follow-up (AUD-029).
         */
        AlternativeSlot: {
            /**
             * Scheduled End
             * Format: date-time
             */
            scheduled_end: string;
            /**
             * Scheduled Start
             * Format: date-time
             */
            scheduled_start: string;
        };
        /**
         * AnswerProvenance
         * @description Where a recorded intake value came from (AUD-022).
         *
         *     Shown to the reviewer so a value the model extracted can be told apart
         *     from the patient's own words recorded as typed.
         * @enum {string}
         */
        AnswerProvenance: "model_extracted" | "verbatim_answer";
        /**
         * AppointmentCreate
         * @description Payload for scheduling a new appointment (admin-only).
         */
        AppointmentCreate: {
            /**
             * Doctor Id
             * Format: uuid
             */
            doctor_id: string;
            /** Encounter Id */
            encounter_id?: string | null;
            /**
             * Patient Id
             * Format: uuid
             */
            patient_id: string;
            /** Reason */
            reason: string;
            /**
             * Scheduled End
             * Format: date-time
             */
            scheduled_end: string;
            /**
             * Scheduled Start
             * Format: date-time
             */
            scheduled_start: string;
        };
        /**
         * AppointmentPublic
         * @description Public representation of an appointment.
         */
        AppointmentPublic: {
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /**
             * Doctor Id
             * Format: uuid
             */
            doctor_id: string;
            /** Encounter Id */
            encounter_id: string | null;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /**
             * Patient Id
             * Format: uuid
             */
            patient_id: string;
            /** Reason */
            reason: string;
            /**
             * Scheduled End
             * Format: date-time
             */
            scheduled_end: string;
            /**
             * Scheduled Start
             * Format: date-time
             */
            scheduled_start: string;
            status: components["schemas"]["AppointmentStatus"];
            /**
             * Updated At
             * Format: date-time
             */
            updated_at: string;
        };
        /**
         * AppointmentStatus
         * @description Lifecycle of an appointment.
         *
         *     Transitions: scheduled -> completed, scheduled -> cancelled.
         *     ``completed`` and ``cancelled`` are terminal.
         * @enum {string}
         */
        AppointmentStatus: "scheduled" | "completed" | "cancelled";
        /**
         * AppointmentStatusUpdate
         * @description Payload for cancelling/completing an appointment.
         */
        AppointmentStatusUpdate: {
            status: components["schemas"]["AppointmentStatus"];
        };
        /**
         * AuditEventPublic
         * @description Public representation of an audit event.
         */
        AuditEventPublic: {
            /** Action */
            action: string;
            /** Actor Id */
            actor_id: string | null;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /**
             * Entity Id
             * Format: uuid
             */
            entity_id: string;
            /** Entity Type */
            entity_type: string;
            /** Event Metadata */
            event_metadata: {
                [key: string]: unknown;
            };
            /**
             * Id
             * Format: uuid
             */
            id: string;
            outcome: components["schemas"]["AuditOutcome"];
        };
        /**
         * AuditOutcome
         * @description Outcome recorded on an audit event.
         * @enum {string}
         */
        AuditOutcome: "success" | "failure";
        /** Body_login_api_v1_auth_login_post */
        Body_login_api_v1_auth_login_post: {
            /** Client Id */
            client_id?: string | null;
            /**
             * Client Secret
             * Format: password
             */
            client_secret?: string | null;
            /** Grant Type */
            grant_type?: string | null;
            /**
             * Password
             * Format: password
             */
            password: string;
            /**
             * Scope
             * @default
             */
            scope?: string;
            /** Username */
            username: string;
        };
        /** Body_upload_patient_file_api_v1_patients__patient_id__files_post */
        Body_upload_patient_file_api_v1_patients__patient_id__files_post: {
            /** @default other */
            category?: components["schemas"]["PatientFileCategory"];
            /** Description */
            description?: string | null;
            /** Encounter Id */
            encounter_id?: string | null;
            /** File */
            file: string;
            /** Original Filename */
            original_filename: string;
        };
        /**
         * CitedPassagePublic
         * @description Which exact knowledge passage a revision cited (AUD-021).
         *
         *     ``content_sha256`` pins the cited text; compare it with the live passage
         *     to see whether the source changed since the draft was written.
         */
        CitedPassagePublic: {
            /** Chunk Id */
            chunk_id: string;
            /**
             * Content Sha256
             * @default
             */
            content_sha256?: string;
            /**
             * Document Id
             * @default
             */
            document_id?: string;
            /**
             * Index Generation
             * @default
             */
            index_generation?: string;
            /**
             * Section
             * @default
             */
            section?: string;
            /**
             * Source Reference
             * @default
             */
            source_reference?: string;
            /**
             * Title
             * @default
             */
            title?: string;
            /**
             * Version
             * @default
             */
            version?: string;
        };
        /**
         * ClaimSource
         * @description Where one claim came from, in real clinical identifiers.
         *
         *     This is what the API exposes; the internal ``FactEvidence`` reference
         *     string stays in :attr:`SummaryClaim.evidence_refs` for traceability.
         */
        ClaimSource: {
            /** Document Id */
            document_id?: string | null;
            /** Encounter Id */
            encounter_id?: string | null;
            /** Intake Id */
            intake_id?: string | null;
            /** Recorded At */
            recorded_at?: string | null;
            source_kind: components["schemas"]["HistoricalFactSourceKind"];
        };
        /**
         * ClaimedFactField
         * @enum {string}
         */
        ClaimedFactField: "allergies" | "medications" | "vitals" | "labs" | "procedures" | "history" | "other";
        /**
         * ClinicalDocumentCreate
         * @description Payload for manually authoring a new clinical document (doctor-only).
         */
        ClinicalDocumentCreate: {
            /** Content */
            content: string;
            document_type: components["schemas"]["ClinicalDocumentType"];
        };
        /**
         * ClinicalDocumentPublic
         * @description Public representation of a clinical document.
         */
        ClinicalDocumentPublic: {
            /**
             * Authored By Id
             * Format: uuid
             */
            authored_by_id: string;
            /** Content */
            content: string;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            document_type: components["schemas"]["ClinicalDocumentType"];
            /**
             * Encounter Id
             * Format: uuid
             */
            encounter_id: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Rejection Reason */
            rejection_reason: string | null;
            /** Reviewed By Id */
            reviewed_by_id: string | null;
            status: components["schemas"]["ClinicalDocumentStatus"];
            /**
             * Updated At
             * Format: date-time
             */
            updated_at: string;
            /** Version */
            version: number;
        };
        /**
         * ClinicalDocumentReject
         * @description Payload for rejecting a document.
         *
         *     ``reason`` is required and must be non-empty (Phase 2 spec Section 12:
         *     "an empty rejection reason defeats the purpose of capturing it").
         */
        ClinicalDocumentReject: {
            /** Reason */
            reason: string;
            /** Version */
            version: number;
        };
        /**
         * ClinicalDocumentStatus
         * @description Canonical clinical-document lifecycle.
         *
         *     Valid transitions (enforced by ``ClinicalDocumentService``):
         *         drafted        -> pending_review
         *         pending_review -> finalized
         *         pending_review -> rejected
         *         rejected       -> drafted   (confirmed: unlimited, no cap in Phase 2)
         *     ``finalized`` is terminal. There is no separate ``approved`` state —
         *     approval is recorded as an audit event; ``finalized`` is the resulting
         *     document state (see Phase 2 spec Section 10).
         * @enum {string}
         */
        ClinicalDocumentStatus: "drafted" | "pending_review" | "finalized" | "rejected";
        /**
         * ClinicalDocumentTransition
         * @description Payload for a state transition that carries no extra data
         *     (submit-for-review, finalize, reopen).
         */
        ClinicalDocumentTransition: {
            /** Version */
            version: number;
        };
        /**
         * ClinicalDocumentType
         * @description Supported manual clinical document types (Phase 2: manually authored).
         * @enum {string}
         */
        ClinicalDocumentType: "soap_note" | "consultation_summary" | "referral_letter";
        /**
         * ClinicalDocumentUpdate
         * @description Payload for editing document content while it is still ``drafted``.
         *
         *     ``version`` must match the document's current version — the caller's
         *     optimistic-concurrency token (Phase 2 spec Section 11).
         */
        ClinicalDocumentUpdate: {
            /** Content */
            content: string;
            /** Version */
            version: number;
        };
        /**
         * ClinicalProposal
         * @description One workflow/review suggestion, exactly as shown to the clinician.
         *
         *     Immutable. It is a *proposal for a human to consider*, not a clinical
         *     finding and not an action: nothing in this object can change patient
         *     state, and nothing here asserts a diagnosis.
         *
         *     ``grounding_verdict`` is the existing grounding verdict for the evidence
         *     the proposal rests on. A proposal whose evidence is not ``SUPPORTED`` is
         *     still representable - it must simply never be *presented* as grounded, and
         *     the model's rationale is not evidence.
         */
        ClinicalProposal: {
            /** Action */
            action: string;
            /**
             * Conflicts
             * @default []
             */
            conflicts?: components["schemas"]["SummaryConflict"][];
            /** Correlation Id */
            correlation_id?: string | null;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /**
             * Created By Id
             * Format: uuid
             */
            created_by_id: string;
            /** Encounter Id */
            encounter_id?: string | null;
            /**
             * Evidence
             * @default []
             */
            evidence?: components["schemas"]["ClaimSource"][];
            /**
             * Evidence Refs
             * @default []
             */
            evidence_refs?: string[];
            /**
             * Gaps
             * @default []
             */
            gaps?: components["schemas"]["InformationGap"][];
            grounding_reason: components["schemas"]["VerdictReason"];
            grounding_verdict: components["schemas"]["FactVerdict"];
            /**
             * Id
             * Format: uuid
             */
            id: string;
            kind: components["schemas"]["ProposalKind"];
            /**
             * Patient Id
             * Format: uuid
             */
            patient_id: string;
            proposer: components["schemas"]["ProposalProvenance"];
            /**
             * Rationale
             * @default
             */
            rationale?: string;
            /** @default proposed */
            status?: components["schemas"]["ProposalStatus"];
            /** Updated At */
            updated_at?: string | null;
            /** Version */
            version: number;
        };
        /**
         * ClinicalProposalGenerateRequest
         * @description Generate workflow proposals for one patient.
         *
         *     Every field is bounded. ``encounter_id`` scopes the evidence to one
         *     encounter; ``encounter_limit`` bounds how much history reaches the model,
         *     matching the 11B retrieval contract.
         */
        ClinicalProposalGenerateRequest: {
            /** Encounter Id */
            encounter_id?: string | null;
            /**
             * Encounter Limit
             * @default 20
             */
            encounter_limit?: number;
            /**
             * Patient Id
             * Format: uuid
             */
            patient_id: string;
        };
        /** CommunicationDraftPublic */
        CommunicationDraftPublic: {
            /**
             * Action Execution Id
             * Format: uuid
             */
            action_execution_id: string;
            /** Body */
            body: string;
            communication_type: components["schemas"]["CommunicationDraftType"];
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /**
             * Encounter Id
             * Format: uuid
             */
            encounter_id: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /**
             * Patient Id
             * Format: uuid
             */
            patient_id: string;
            status: components["schemas"]["CommunicationDraftStatus"];
            /** Subject */
            subject: string;
            /**
             * Updated At
             * Format: date-time
             */
            updated_at: string;
            /**
             * Workflow Id
             * Format: uuid
             */
            workflow_id: string;
        };
        /**
         * CommunicationDraftStatus
         * @description A communication draft is never sent. ``draft`` is the only status.
         * @enum {string}
         */
        CommunicationDraftStatus: "draft";
        /**
         * CommunicationDraftType
         * @description Category of a patient communication draft. Not a delivery channel.
         * @enum {string}
         */
        CommunicationDraftType: "patient_message" | "follow_up_summary" | "care_instruction";
        /**
         * CounsellingCategory
         * @description What a counselling session was about.
         * @enum {string}
         */
        CounsellingCategory: "medication" | "lifestyle" | "diet" | "disease_education" | "procedure_consent" | "discharge" | "other";
        /**
         * CounsellingFormat
         * @description How the counselling was delivered.
         * @enum {string}
         */
        CounsellingFormat: "in_person" | "phone" | "video" | "written";
        /**
         * CounsellingOutcome
         * @description The understanding recorded at the end of a counselling session.
         *
         *     Deliberately a *recorded observation*, not an inference: the counsellor
         *     states what was observed, MediFlow never derives a patient's level of
         *     understanding from anything else in the record.
         * @enum {string}
         */
        CounsellingOutcome: "understood" | "partially_understood" | "needs_follow_up";
        /**
         * CounsellingSessionCreate
         * @description Payload for recording a counselling session.
         */
        CounsellingSessionCreate: {
            category: components["schemas"]["CounsellingCategory"];
            /**
             * Counsellor Id
             * Format: uuid
             */
            counsellor_id: string;
            /** Duration Minutes */
            duration_minutes?: number | null;
            /** Encounter Id */
            encounter_id?: string | null;
            /** Follow Up Notes */
            follow_up_notes?: string | null;
            /**
             * Follow Up Required
             * @default false
             */
            follow_up_required?: boolean;
            format: components["schemas"]["CounsellingFormat"];
            /** Materials Provided */
            materials_provided?: string | null;
            /**
             * Patient Id
             * Format: uuid
             */
            patient_id: string;
            /**
             * Session Date
             * Format: date-time
             */
            session_date: string;
            /** Summary */
            summary: string;
            /** Topic */
            topic: string;
            understanding: components["schemas"]["CounsellingOutcome"];
        };
        /**
         * CounsellingSessionPublic
         * @description Public representation of one counselling session.
         */
        CounsellingSessionPublic: {
            category: components["schemas"]["CounsellingCategory"];
            /**
             * Counsellor Id
             * Format: uuid
             */
            counsellor_id: string;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Duration Minutes */
            duration_minutes: number | null;
            /** Encounter Id */
            encounter_id: string | null;
            /** Follow Up Notes */
            follow_up_notes: string | null;
            /** Follow Up Required */
            follow_up_required: boolean;
            format: components["schemas"]["CounsellingFormat"];
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Materials Provided */
            materials_provided: string | null;
            /**
             * Patient Id
             * Format: uuid
             */
            patient_id: string;
            /**
             * Recorded By Id
             * Format: uuid
             */
            recorded_by_id: string;
            /**
             * Session Date
             * Format: date-time
             */
            session_date: string;
            /** Summary */
            summary: string;
            /** Topic */
            topic: string;
            understanding: components["schemas"]["CounsellingOutcome"];
            /**
             * Updated At
             * Format: date-time
             */
            updated_at: string;
            /** Version */
            version: number;
        };
        /**
         * CounsellingSessionUpdate
         * @description Payload for correcting a recorded counselling session.
         *
         *     Partial by design; :meth:`populated_fields` returns only what the caller
         *     actually sent so a partial update can never blank an existing value.
         */
        CounsellingSessionUpdate: {
            category?: components["schemas"]["CounsellingCategory"] | null;
            /** Counsellor Id */
            counsellor_id?: string | null;
            /** Duration Minutes */
            duration_minutes?: number | null;
            /** Follow Up Notes */
            follow_up_notes?: string | null;
            /** Follow Up Required */
            follow_up_required?: boolean | null;
            format?: components["schemas"]["CounsellingFormat"] | null;
            /** Materials Provided */
            materials_provided?: string | null;
            /** Session Date */
            session_date?: string | null;
            /** Summary */
            summary?: string | null;
            /** Topic */
            topic?: string | null;
            understanding?: components["schemas"]["CounsellingOutcome"] | null;
            /** Version */
            version: number;
        };
        /** CreateFollowUpAppointmentRequest */
        CreateFollowUpAppointmentRequest: {
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            action_type: "create_follow_up_appointment";
            /** Reason */
            reason: string;
            /**
             * Scheduled End
             * Format: date-time
             */
            scheduled_end: string;
            /**
             * Scheduled Start
             * Format: date-time
             */
            scheduled_start: string;
        };
        /** CreatePatientTaskRequest */
        CreatePatientTaskRequest: {
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            action_type: "create_patient_task";
            /**
             * Description
             * @default
             */
            description?: string;
            /** Due At */
            due_at?: string | null;
            /** Title */
            title: string;
        };
        /**
         * Demographics
         * @description Demographic/contact fields, exactly as the ``Patient`` model holds them.
         */
        Demographics: {
            /** Address */
            address?: string | null;
            /**
             * Date Of Birth
             * Format: date
             */
            date_of_birth: string;
            /** Email */
            email?: string | null;
            /** First Name */
            first_name: string;
            /** Last Name */
            last_name: string;
            /** Phone Number */
            phone_number: string;
            /**
             * Sex
             * @enum {string}
             */
            sex: "male" | "female" | "other" | "unspecified";
        };
        /**
         * DemographicsReview
         * @description What we already know, what is missing, and what just changed.
         */
        DemographicsReview: {
            /** Known */
            known?: {
                [key: string]: unknown;
            };
            /**
             * Missing
             * @default []
             */
            missing?: string[];
            /**
             * Newly Supplied
             * @default []
             */
            newly_supplied?: string[];
            /** Updated */
            updated?: {
                [key: string]: [
                    unknown,
                    unknown
                ];
            };
        };
        /**
         * DocumentRevisionPublic
         * @description One immutable generated draft version. Not a ClinicalDocument.
         */
        DocumentRevisionPublic: {
            /** Cited Passages */
            cited_passages?: components["schemas"]["CitedPassagePublic"][];
            /** Clinical Document Id */
            clinical_document_id: string | null;
            /** Content */
            content: string;
            /** Created At */
            created_at?: string | null;
            /**
             * Document Insufficient
             * @default false
             */
            document_insufficient?: boolean;
            /** Document Type */
            document_type?: string | null;
            /**
             * Encounter Id
             * Format: uuid
             */
            encounter_id: string;
            /** Generation Attempt */
            generation_attempt: number;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Llm Model */
            llm_model?: string | null;
            /** Llm Provider */
            llm_provider?: string | null;
            /** Missing Information */
            missing_information?: string[];
            /** Prompt Sha256 */
            prompt_sha256?: string | null;
            /** Prompt Version */
            prompt_version?: string | null;
            /** Reviewer Feedback */
            reviewer_feedback?: string | null;
            /** Reviewer Id */
            reviewer_id?: string | null;
            /** Sections */
            sections?: components["schemas"]["DocumentationSectionPublic"][];
            /** Source Revision Id */
            source_revision_id?: string | null;
            /** Version Number */
            version_number: number;
            /**
             * Workflow Id
             * Format: uuid
             */
            workflow_id: string;
        };
        /**
         * DocumentationDraftPublic
         * @description Review DTO for the generated draft. Not a ClinicalDocument.
         */
        DocumentationDraftPublic: {
            /** Content */
            content: string;
            /**
             * Document Insufficient
             * @default false
             */
            document_insufficient?: boolean;
            /** Document Type */
            document_type: string;
            /** Llm Model */
            llm_model?: string | null;
            /** Llm Provider */
            llm_provider?: string | null;
            /** Missing Information */
            missing_information?: string[];
            /** Prompt Sha256 */
            prompt_sha256?: string | null;
            /** Prompt Version */
            prompt_version?: string | null;
            /** Sections */
            sections?: components["schemas"]["DocumentationSectionPublic"][];
        };
        /** DocumentationSectionPublic */
        DocumentationSectionPublic: {
            /** Citation Ids */
            citation_ids?: string[];
            /** Name */
            name: string;
            /** Patient Source Ids */
            patient_source_ids?: string[];
            /** Provenance */
            provenance: string;
            /** Text */
            text: string;
        };
        /**
         * EncounterCreate
         * @description Payload for creating a new encounter (admin-only).
         */
        EncounterCreate: {
            /**
             * Assigned Doctor Id
             * Format: uuid
             */
            assigned_doctor_id: string;
            /**
             * Patient Id
             * Format: uuid
             */
            patient_id: string;
            /** Reason */
            reason: string;
        };
        /**
         * EncounterPublic
         * @description Public representation of an encounter.
         */
        EncounterPublic: {
            /**
             * Assigned Doctor Id
             * Format: uuid
             */
            assigned_doctor_id: string;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /**
             * Patient Id
             * Format: uuid
             */
            patient_id: string;
            /** Reason */
            reason: string;
            status: components["schemas"]["EncounterStatus"];
            /**
             * Updated At
             * Format: date-time
             */
            updated_at: string;
        };
        /**
         * EncounterStatus
         * @description Lifecycle of a patient encounter (visit).
         *
         *     Transitions enforced server-side by ``EncounterService``:
         *         scheduled -> in_progress -> completed
         *         scheduled -> cancelled
         *         in_progress -> cancelled
         *     ``completed`` and ``cancelled`` are terminal.
         * @enum {string}
         */
        EncounterStatus: "scheduled" | "in_progress" | "completed" | "cancelled";
        /**
         * EncounterStatusUpdate
         * @description Payload for transitioning an encounter's status.
         */
        EncounterStatusUpdate: {
            status: components["schemas"]["EncounterStatus"];
        };
        /**
         * ErrorResponse
         * @description The single, consistent error envelope returned for every 4xx/5xx.
         */
        ErrorResponse: {
            /**
             * Correlation Id
             * @description Correlation id for tracing this request server-side.
             */
            correlation_id: string;
            /**
             * Details
             * @description Optional structured error details.
             */
            details?: unknown | null;
            /**
             * Error Code
             * @description Stable, machine-readable error identifier.
             */
            error_code: string;
            /**
             * Message
             * @description Human-readable, client-safe error message.
             */
            message: string;
        };
        /**
         * ExtractionProvenance
         * @description The model and exact prompt template that extracted an intake value (AUD-051).
         */
        ExtractionProvenance: {
            /** Model */
            model?: string | null;
            /** Prompt Sha256 */
            prompt_sha256?: string | null;
            /** Prompt Version */
            prompt_version?: string | null;
            /** Provider */
            provider?: string | null;
        };
        /**
         * FactVerdict
         * @description The four-valued grounding verdict. Mirrors ``ClaimStatus`` across the
         *     module boundary: ``app.llm`` must not depend on ``app.evaluation``.
         * @enum {string}
         */
        FactVerdict: "supported" | "contradicted" | "unverifiable" | "unsupported";
        /**
         * FieldProvenance
         * @enum {string}
         */
        FieldProvenance: "patient_record" | "knowledge_evidence" | "synthesis" | "unavailable" | "unknown" | "insufficient_evidence" | "clinician_required";
        /** GenerateCommunicationDraftRequest */
        GenerateCommunicationDraftRequest: {
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            action_type: "generate_patient_communication_draft";
            /** Body */
            body: string;
            /**
             * Communication Type
             * @enum {string}
             */
            communication_type: "patient_message" | "follow_up_summary" | "care_instruction";
            /** Subject */
            subject: string;
        };
        /**
         * GenerationStatus
         * @description How the summary narrative came to exist.
         * @enum {string}
         */
        GenerationStatus: "generated" | "degraded" | "failed";
        /** HTTPValidationError */
        HTTPValidationError: {
            /** Detail */
            detail?: components["schemas"]["ValidationError"][];
        };
        /**
         * HealthResponse
         * @description Response body for the health check endpoint.
         */
        HealthResponse: {
            /** App Name */
            app_name: string;
            /** Environment */
            environment: string;
            /**
             * Status
             * @default ok
             */
            status?: string;
        };
        /**
         * HistoricalFact
         * @description One dated, provenance-bearing historical fact.
         *
         *     Every field is explicit so a consumer can see where the fact came from and
         *     how much weight to give it. ``recorded_at`` is ``None`` when the source does
         *     not record a date - it is never invented.
         */
        HistoricalFact: {
            /** Document Id */
            document_id?: string | null;
            /**
             * Encounter Id
             * Format: uuid
             */
            encounter_id: string;
            /** Field */
            field: string;
            /** Intake Id */
            intake_id?: string | null;
            /** Recorded At */
            recorded_at?: string | null;
            source_kind: components["schemas"]["HistoricalFactSourceKind"];
            /** @default unknown */
            status?: components["schemas"]["HistoricalFactStatus"];
            /** Value */
            value: string;
        };
        /**
         * HistoricalFactSourceKind
         * @description Where a historical fact came from. Never conflated.
         * @enum {string}
         */
        HistoricalFactSourceKind: "patient_reported" | "clinician_documented";
        /**
         * HistoricalFactStatus
         * @description How a historical fact stands relative to other facts for the same field.
         *
         *     ``UNKNOWN`` is not a synonym for "current": a fact whose date is not
         *     recorded cannot be ranked against the others, and nothing may infer a date
         *     to make it rankable.
         * @enum {string}
         */
        HistoricalFactStatus: "current" | "superseded" | "unknown";
        /**
         * HistoryBounds
         * @description The bounds the summary was produced under.
         *
         *     Echoed so a reader can always tell a complete history from a bounded one.
         */
        HistoryBounds: {
            /** Created From */
            created_from?: string | null;
            /** Created To */
            created_to?: string | null;
            /** Document Limit Per Encounter */
            document_limit_per_encounter: number;
            /** Encounter Limit */
            encounter_limit: number;
            /**
             * Encounters Truncated
             * @default false
             */
            encounters_truncated?: boolean;
            /**
             * Retrieved At
             * Format: date-time
             */
            retrieved_at: string;
        };
        /**
         * HistoryDocument
         * @description One finalized clinical document attached to a prior encounter.
         */
        HistoryDocument: {
            /** Content */
            content: string;
            /** Created At */
            created_at?: string | null;
            /**
             * Document Id
             * Format: uuid
             */
            document_id: string;
        };
        /**
         * HumanReviewRequestPublic
         * @description Safe, explicit mirror of the LangGraph interrupt payload — never
         *     the raw ``Interrupt`` object itself.
         */
        HumanReviewRequestPublic: {
            /** Clinical Document Id */
            clinical_document_id: string | null;
            /**
             * Encounter Id
             * Format: uuid
             */
            encounter_id: string;
            /** Message */
            message: string;
            /** Type */
            type: string;
            /**
             * Workflow Id
             * Format: uuid
             */
            workflow_id: string;
        };
        /**
         * InformationGap
         * @description One absent piece of information, with the reason it is absent.
         *
         *     Derived, immutable, never persisted independently: the same evidence always
         *     produces the same gap.
         */
        InformationGap: {
            /**
             * Detail
             * @default
             */
            detail?: string;
            /** Field */
            field: string;
            origin: components["schemas"]["InformationGapOrigin"];
            status: components["schemas"]["InformationGapStatus"];
        };
        /**
         * InformationGapOrigin
         * @description Whether the gap comes from the interview or from the record itself.
         * @enum {string}
         */
        InformationGapOrigin: "intake" | "record";
        /**
         * InformationGapStatus
         * @description Why a piece of information is absent. These are never collapsed.
         * @enum {string}
         */
        InformationGapStatus: "not_asked" | "declined" | "unavailable" | "unknown";
        /**
         * IntakeAnswer
         * @description A patient's answer to one question, kept verbatim.
         */
        IntakeAnswer: {
            /** Answer Text */
            answer_text: string;
            /** Question Id */
            question_id: string;
        };
        /** IntakeAnswerRequest */
        IntakeAnswerRequest: {
            answer: components["schemas"]["IntakeAnswer"];
        };
        /**
         * IntakeCompletionStatus
         * @description Explicit completion state of one intake session.
         * @enum {string}
         */
        IntakeCompletionStatus: "in_progress" | "awaiting_answer" | "ready_for_review" | "completed" | "abandoned";
        /**
         * IntakeDecline
         * @description An explicit decision not to answer a question.
         *
         *     Skipping is a recorded human decision, never a silent default and never a
         *     route to completion. ``unavailable`` marks information the patient cannot
         *     provide, which is distinct from simply declining.
         */
        IntakeDecline: {
            /** Question Id */
            question_id: string;
            /**
             * Reason
             * @default skipped
             * @enum {string}
             */
            reason?: "skipped" | "unavailable";
            /** Targets Field */
            targets_field: string;
        };
        /** IntakeDeclineRequest */
        IntakeDeclineRequest: {
            decline: components["schemas"]["IntakeDecline"];
        };
        /**
         * IntakePrefill
         * @description Details captured at the identify step, offered back to later steps.
         */
        IntakePrefill: {
            /** Date Of Birth */
            date_of_birth?: string | null;
            /** Email */
            email?: string | null;
            /** First Name */
            first_name?: string | null;
            /** Last Name */
            last_name?: string | null;
            /** Phone Number */
            phone_number?: string | null;
            /** Reason For Visit */
            reason_for_visit?: string | null;
        };
        /**
         * IntakeQuestion
         * @description One clarifying question. Always information-collecting, never diagnostic.
         */
        IntakeQuestion: {
            /** Prompt */
            prompt: string;
            /** Question Id */
            question_id: string;
            /**
             * Source
             * @enum {string}
             */
            source: "deterministic" | "llm_proposed";
            /** Targets Field */
            targets_field: string;
        };
        /**
         * IntakeRecordCreate
         * @description Payload for manually recording intake data for an encounter.
         */
        IntakeRecordCreate: {
            /**
             * Structured Fields
             * @description Manually-entered structured intake data, e.g. {"chief_complaint": "...", "allergies": "...", "current_medications": "..."}.
             */
            structured_fields: {
                [key: string]: unknown;
            };
        };
        /**
         * IntakeRecordPublic
         * @description Public representation of an intake record.
         */
        IntakeRecordPublic: {
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /**
             * Encounter Id
             * Format: uuid
             */
            encounter_id: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /**
             * Recorded By Id
             * Format: uuid
             */
            recorded_by_id: string;
            /** Structured Fields */
            structured_fields: {
                [key: string]: unknown;
            };
            /**
             * Updated At
             * Format: date-time
             */
            updated_at: string;
            validation_status: components["schemas"]["IntakeValidationStatus"];
            /** Version */
            version: number;
        };
        /**
         * IntakeRecordUpdate
         * @description Payload for editing an existing intake record.
         *
         *     ``version`` is the version the edit was made against (AUD-050).
         */
        IntakeRecordUpdate: {
            /**
             * Structured Fields
             * @description Manually-entered structured intake data, e.g. {"chief_complaint": "...", "allergies": "...", "current_medications": "..."}.
             */
            structured_fields: {
                [key: string]: unknown;
            };
            /** Version */
            version: number;
        };
        /**
         * IntakeStartRequest
         * @description Start an intake session from a completed identification attempt.
         */
        IntakeStartRequest: {
            demographics?: components["schemas"]["Demographics"] | null;
            identity: components["schemas"]["PatientIdentity"];
            /** Reason For Visit */
            reason_for_visit: string;
            /** Resolved Patient Id */
            resolved_patient_id?: string | null;
        };
        /**
         * IntakeState
         * @description Explicit progressive-questioning state.
         *
         *     This is the single source of truth for the interview. Conversational
         *     memory is never relied upon.
         */
        IntakeState: {
            /**
             * Answers
             * @default []
             */
            answers?: components["schemas"]["IntakeAnswer"][];
            /** @default in_progress */
            completion_status?: components["schemas"]["IntakeCompletionStatus"];
            current_question?: components["schemas"]["IntakeQuestion"] | null;
            /** Encounter Id */
            encounter_id: string | null;
            /** Field Generation */
            field_generation?: {
                [key: string]: components["schemas"]["ExtractionProvenance"];
            };
            /** Field Provenance */
            field_provenance?: {
                [key: string]: components["schemas"]["AnswerProvenance"];
            };
            /**
             * Flow
             * @enum {string}
             */
            flow: "new_patient" | "returning_patient";
            /** Known Information */
            known_information?: {
                [key: string]: unknown;
            };
            /**
             * Missing Information
             * @default []
             */
            missing_information?: string[];
            /** Patient Id */
            patient_id: string | null;
            /**
             * Questions Asked
             * @default []
             */
            questions_asked?: components["schemas"]["IntakeQuestion"][];
            /**
             * Session Id
             * Format: uuid
             */
            session_id: string;
            /**
             * Skipped Questions
             * @default []
             */
            skipped_questions?: components["schemas"]["IntakeDecline"][];
            /** Unconfirmed Mentions */
            unconfirmed_mentions?: {
                [key: string]: string;
            };
        };
        /**
         * IntakeStateView
         * @description What the UI needs to render one step of the interview.
         */
        IntakeStateView: {
            demographics_review?: components["schemas"]["DemographicsReview"] | null;
            history?: components["schemas"]["PatientHistory"] | null;
            match?: components["schemas"]["PatientMatchResult"] | null;
            prefill?: components["schemas"]["IntakePrefill"] | null;
            state: components["schemas"]["IntakeState"];
            /**
             * Status
             * @enum {string}
             */
            status: "identifying" | "needs_demographics" | "needs_symptoms" | "questioning" | "ready_for_review" | "completed" | "abandoned";
        };
        /**
         * IntakeValidationStatus
         * @description Whether a manually-entered intake record has all required fields.
         * @enum {string}
         */
        IntakeValidationStatus: "complete" | "incomplete";
        /**
         * InvoiceCreate
         * @description Payload for raising a draft invoice.
         *
         *     The invoice is created in ``draft`` and carries its lines in the same
         *     request: a draft with no lines cannot be issued, so accepting lines
         *     separately would only create a state the system has to reject later.
         */
        InvoiceCreate: {
            /**
             * Currency
             * @default USD
             */
            currency?: string;
            /** Due Date */
            due_date?: string | null;
            /** Encounter Id */
            encounter_id?: string | null;
            /** Lines */
            lines: components["schemas"]["InvoiceLineCreate"][];
            /** Notes */
            notes?: string | null;
            /**
             * Patient Id
             * Format: uuid
             */
            patient_id: string;
            /**
             * Tax Minor
             * @default 0
             */
            tax_minor?: number;
        };
        /**
         * InvoiceLineCreate
         * @description One chargeable item supplied when a draft invoice is created.
         */
        InvoiceLineCreate: {
            /** Description */
            description: string;
            /**
             * Quantity
             * @default 1
             */
            quantity?: number;
            /** Unit Price Minor */
            unit_price_minor: number;
        };
        /**
         * InvoiceLinePublic
         * @description Public representation of one invoice line.
         */
        InvoiceLinePublic: {
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Description */
            description: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /**
             * Invoice Id
             * Format: uuid
             */
            invoice_id: string;
            /** Line Total Minor */
            line_total_minor: number;
            /** Quantity */
            quantity: number;
            /** Unit Price Minor */
            unit_price_minor: number;
        };
        /**
         * InvoicePublic
         * @description Public representation of an invoice.
         *
         *     ``invoice_number`` and ``balance_due_minor`` are derived on the model, not
         *     stored; they are included here so a client never has to recompute them.
         */
        InvoicePublic: {
            /** Amount Paid Minor */
            amount_paid_minor: number;
            /** Balance Due Minor */
            balance_due_minor: number;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /**
             * Created By Id
             * Format: uuid
             */
            created_by_id: string;
            /** Currency */
            currency: string;
            /** Due Date */
            due_date: string | null;
            /** Encounter Id */
            encounter_id: string | null;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Invoice Number */
            invoice_number: string;
            /** Issue Date */
            issue_date: string | null;
            /** Notes */
            notes: string | null;
            /**
             * Patient Id
             * Format: uuid
             */
            patient_id: string;
            status: components["schemas"]["InvoiceStatus"];
            /** Subtotal Minor */
            subtotal_minor: number;
            /** Tax Minor */
            tax_minor: number;
            /** Total Minor */
            total_minor: number;
            /**
             * Updated At
             * Format: date-time
             */
            updated_at: string;
        };
        /**
         * InvoiceStatus
         * @description Lifecycle of a patient invoice.
         *
         *     Transitions (enforced by ``BillingService``):
         *         draft          -> issued     (requires at least one line)
         *         draft          -> void
         *         issued         -> partially_paid
         *         issued         -> paid
         *         issued         -> void       (only while nothing has been paid)
         *         partially_paid -> paid
         *         partially_paid -> void       (only when the balance is settled)
         *
         *     ``paid`` and ``void`` are terminal. An invoice is never edited after it is
         *     issued: a correction is a void plus a new invoice, so the financial trail
         *     stays append-only.
         * @enum {string}
         */
        InvoiceStatus: "draft" | "issued" | "partially_paid" | "paid" | "void";
        /** KnowledgeBackendHealthPublic */
        KnowledgeBackendHealthPublic: {
            /** Configured */
            configured: boolean;
            /** Detail */
            detail: string;
            /** Initialized */
            initialized: boolean;
            /** Name */
            name: string;
            /** Reachable */
            reachable: boolean;
        };
        /** KnowledgeEvidencePublic */
        KnowledgeEvidencePublic: {
            /** Evidence Found */
            evidence_found: boolean;
            /** Passages */
            passages?: components["schemas"]["KnowledgePassagePublic"][];
            /** Query */
            query?: string | null;
        };
        /** KnowledgeHealthResponse */
        KnowledgeHealthResponse: {
            /** Backends */
            backends: components["schemas"]["KnowledgeBackendHealthPublic"][];
            /** Status */
            status: string;
        };
        /** KnowledgePassagePublic */
        KnowledgePassagePublic: {
            /** Chunk Id */
            chunk_id: string;
            /** Document Id */
            document_id: string;
            /** Final Rank */
            final_rank?: number | null;
            /** Section */
            section: string;
            /** Source Reference */
            source_reference: string;
            /** Title */
            title: string;
            /** Version */
            version: string;
        };
        /** KnowledgeRetrieveRequest */
        KnowledgeRetrieveRequest: {
            /** Candidate K */
            candidate_k?: number | null;
            /** Filters */
            filters?: {
                [key: string]: unknown;
            } | null;
            /** Query */
            query: string;
            /**
             * Strategy
             * @default hybrid
             * @enum {string}
             */
            strategy?: "hybrid" | "semantic" | "lexical";
            /**
             * Top K
             * @default 5
             */
            top_k?: number;
        };
        /** KnowledgeRetrieveResponse */
        KnowledgeRetrieveResponse: {
            /** Query */
            query: string;
            /** Results */
            results: components["schemas"]["RankedPassagePublic"][];
            retrieval_metadata: components["schemas"]["RetrievalMetadataPublic"];
        };
        /**
         * MedicationRecordCreate
         * @description Payload for adding a medication to a patient's history.
         */
        MedicationRecordCreate: {
            /** Dose */
            dose?: string | null;
            /** Encounter Id */
            encounter_id?: string | null;
            /** End Date */
            end_date?: string | null;
            /** Frequency */
            frequency?: string | null;
            /** Indication */
            indication?: string | null;
            /** Name */
            name: string;
            /** Notes */
            notes?: string | null;
            /**
             * Patient Id
             * Format: uuid
             */
            patient_id: string;
            /** Prescribed By Id */
            prescribed_by_id?: string | null;
            /** Route */
            route?: string | null;
            /** Start Date */
            start_date?: string | null;
            /** @default active */
            status?: components["schemas"]["MedicationStatus"];
            /** Strength */
            strength?: string | null;
        };
        /**
         * MedicationRecordPublic
         * @description Public representation of one medication history entry.
         */
        MedicationRecordPublic: {
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /**
             * Created By Id
             * Format: uuid
             */
            created_by_id: string;
            /** Dose */
            dose: string | null;
            /** Encounter Id */
            encounter_id: string | null;
            /** End Date */
            end_date: string | null;
            /** Frequency */
            frequency: string | null;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Indication */
            indication: string | null;
            /** Name */
            name: string;
            /** Notes */
            notes: string | null;
            /**
             * Patient Id
             * Format: uuid
             */
            patient_id: string;
            /** Prescribed By Id */
            prescribed_by_id: string | null;
            /** Route */
            route: string | null;
            /** Start Date */
            start_date: string | null;
            status: components["schemas"]["MedicationStatus"];
            /** Strength */
            strength: string | null;
            /**
             * Updated At
             * Format: date-time
             */
            updated_at: string;
            /** Version */
            version: number;
        };
        /**
         * MedicationRecordUpdate
         * @description Payload for correcting an entry in a patient's medication history.
         *
         *     Partial by design: a correction typically touches one field (a status, an
         *     end date) and must not be able to blank out the rest of the record. Use
         *     :meth:`populated_fields` to see only what the caller actually sent.
         */
        MedicationRecordUpdate: {
            /** Dose */
            dose?: string | null;
            /** End Date */
            end_date?: string | null;
            /** Frequency */
            frequency?: string | null;
            /** Indication */
            indication?: string | null;
            /** Name */
            name?: string | null;
            /** Notes */
            notes?: string | null;
            /** Prescribed By Id */
            prescribed_by_id?: string | null;
            /** Route */
            route?: string | null;
            /** Start Date */
            start_date?: string | null;
            status?: components["schemas"]["MedicationStatus"] | null;
            /** Strength */
            strength?: string | null;
            /** Version */
            version: number;
        };
        /**
         * MedicationStatus
         * @description Lifecycle of one entry in a patient's medication history.
         *
         *     A medication entry is *recorded history*, never a prescription order:
         *     MediFlow does not prescribe, so there is no ``prescribed``/``dispensed``
         *     state machine here. The lifecycle only describes what the record currently
         *     asserts about the medication:
         *
         *         active    -> stopped     (deliberately discontinued)
         *         active    -> completed   (course finished as planned)
         *         active    -> on_hold     (temporarily suspended)
         *         on_hold   -> active      (resumed)
         *         on_hold   -> stopped
         *         stopped   -> active      (restarted; recorded as a new assertion)
         *         completed -> active      (restarted after a completed course)
         *
         *     ``stopped`` and ``completed`` are *not* terminal — restarting a medication
         *     is a real clinical event and must stay on the same line so the history
         *     reads as one medication, not three.
         * @enum {string}
         */
        MedicationStatus: "active" | "on_hold" | "stopped" | "completed";
        /**
         * OidcExchangeRequest
         * @description An ID token from the identity provider, exchanged for a session (AUD-038).
         *
         *     The BFF sends the ID token it received from the token endpoint and the
         *     nonce it put in the authorization request. Validation errors never echo
         *     the token: ``id_token`` is a credential field for the error sanitizer.
         */
        OidcExchangeRequest: {
            /** Id Token */
            id_token: string;
            /** Nonce */
            nonce: string;
        };
        /** Page[AppointmentPublic] */
        Page_AppointmentPublic_: {
            /** Items */
            items: components["schemas"]["AppointmentPublic"][];
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
            /** Total */
            total: number;
        };
        /** Page[AuditEventPublic] */
        Page_AuditEventPublic_: {
            /** Items */
            items: components["schemas"]["AuditEventPublic"][];
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
            /** Total */
            total: number;
        };
        /** Page[ClinicalDocumentPublic] */
        Page_ClinicalDocumentPublic_: {
            /** Items */
            items: components["schemas"]["ClinicalDocumentPublic"][];
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
            /** Total */
            total: number;
        };
        /** Page[ClinicalProposal] */
        Page_ClinicalProposal_: {
            /** Items */
            items: components["schemas"]["ClinicalProposal"][];
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
            /** Total */
            total: number;
        };
        /** Page[CommunicationDraftPublic] */
        Page_CommunicationDraftPublic_: {
            /** Items */
            items: components["schemas"]["CommunicationDraftPublic"][];
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
            /** Total */
            total: number;
        };
        /** Page[CounsellingSessionPublic] */
        Page_CounsellingSessionPublic_: {
            /** Items */
            items: components["schemas"]["CounsellingSessionPublic"][];
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
            /** Total */
            total: number;
        };
        /** Page[DocumentRevisionPublic] */
        Page_DocumentRevisionPublic_: {
            /** Items */
            items: components["schemas"]["DocumentRevisionPublic"][];
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
            /** Total */
            total: number;
        };
        /** Page[EncounterPublic] */
        Page_EncounterPublic_: {
            /** Items */
            items: components["schemas"]["EncounterPublic"][];
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
            /** Total */
            total: number;
        };
        /** Page[IntakeRecordPublic] */
        Page_IntakeRecordPublic_: {
            /** Items */
            items: components["schemas"]["IntakeRecordPublic"][];
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
            /** Total */
            total: number;
        };
        /** Page[InvoiceLinePublic] */
        Page_InvoiceLinePublic_: {
            /** Items */
            items: components["schemas"]["InvoiceLinePublic"][];
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
            /** Total */
            total: number;
        };
        /** Page[InvoicePublic] */
        Page_InvoicePublic_: {
            /** Items */
            items: components["schemas"]["InvoicePublic"][];
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
            /** Total */
            total: number;
        };
        /** Page[MedicationRecordPublic] */
        Page_MedicationRecordPublic_: {
            /** Items */
            items: components["schemas"]["MedicationRecordPublic"][];
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
            /** Total */
            total: number;
        };
        /** Page[PatientFilePublic] */
        Page_PatientFilePublic_: {
            /** Items */
            items: components["schemas"]["PatientFilePublic"][];
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
            /** Total */
            total: number;
        };
        /** Page[PatientPublic] */
        Page_PatientPublic_: {
            /** Items */
            items: components["schemas"]["PatientPublic"][];
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
            /** Total */
            total: number;
        };
        /** Page[PatientTaskPublic] */
        Page_PatientTaskPublic_: {
            /** Items */
            items: components["schemas"]["PatientTaskPublic"][];
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
            /** Total */
            total: number;
        };
        /** Page[PaymentPublic] */
        Page_PaymentPublic_: {
            /** Items */
            items: components["schemas"]["PaymentPublic"][];
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
            /** Total */
            total: number;
        };
        /** Page[PreVisitSummary] */
        Page_PreVisitSummary_: {
            /** Items */
            items: components["schemas"]["PreVisitSummary"][];
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
            /** Total */
            total: number;
        };
        /** Page[ProposalDecision] */
        Page_ProposalDecision_: {
            /** Items */
            items: components["schemas"]["ProposalDecision"][];
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
            /** Total */
            total: number;
        };
        /** Page[UserPublic] */
        Page_UserPublic_: {
            /** Items */
            items: components["schemas"]["UserPublic"][];
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
            /** Total */
            total: number;
        };
        /** Page[WorkflowActionExecutionPublic] */
        Page_WorkflowActionExecutionPublic_: {
            /** Items */
            items: components["schemas"]["WorkflowActionExecutionPublic"][];
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
            /** Total */
            total: number;
        };
        /**
         * PatientCreate
         * @description Payload for registering a new patient.
         */
        PatientCreate: {
            /** Address */
            address?: string | null;
            /**
             * Date Of Birth
             * Format: date
             */
            date_of_birth: string;
            /** Email */
            email?: string | null;
            /** First Name */
            first_name: string;
            /** Last Name */
            last_name: string;
            /** Phone Number */
            phone_number: string;
            /** Sex */
            sex: string;
        };
        /**
         * PatientDemographicsSummary
         * @description Demographics safe to surface in a retrieval result.
         *
         *     Deliberately mirrors the Phase 4 ``PatientDemographicRow`` projection:
         *     ``phone_number``, ``email`` and ``address`` are contact/administrative
         *     fields and stay in the database. Do not widen this without revisiting that
         *     decision explicitly.
         */
        PatientDemographicsSummary: {
            /**
             * Date Of Birth
             * Format: date
             */
            date_of_birth: string;
            /** First Name */
            first_name: string;
            /** Last Name */
            last_name: string;
            /**
             * Sex
             * @enum {string}
             */
            sex: "male" | "female" | "other" | "unspecified";
        };
        /**
         * PatientFileCategory
         * @description What a patient file attachment is.
         *
         *     A coarse clinical category so a chart can be browsed without opening
         *     every attachment. It is metadata only — the file bytes are never
         *     interpreted, parsed, or used as a source of clinical facts.
         * @enum {string}
         */
        PatientFileCategory: "medication" | "lab_result" | "imaging" | "referral" | "consent" | "other";
        /**
         * PatientFilePublic
         * @description Public representation of a patient file attachment.
         */
        PatientFilePublic: {
            category: components["schemas"]["PatientFileCategory"];
            /** Content Type */
            content_type: string;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Description */
            description: string | null;
            /** Encounter Id */
            encounter_id: string | null;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Original Filename */
            original_filename: string;
            /**
             * Patient Id
             * Format: uuid
             */
            patient_id: string;
            /** Sha256 */
            sha256: string;
            /** Size Bytes */
            size_bytes: number;
            /**
             * Updated At
             * Format: date-time
             */
            updated_at: string;
            /**
             * Uploaded By Id
             * Format: uuid
             */
            uploaded_by_id: string;
        };
        /**
         * PatientHistory
         * @description Authorized, patient-scoped history. Nothing here is inferred.
         *
         *     Contact details are deliberately absent: this mirrors the Phase 4
         *     ``PatientDemographicRow`` policy that contact/administrative fields stay in
         *     the database and do not enter a retrieval result.
         */
        PatientHistory: {
            /**
             * Allergies
             * @default []
             */
            allergies?: components["schemas"]["HistoricalFact"][];
            /** Created From */
            created_from?: string | null;
            /** Created To */
            created_to?: string | null;
            demographics: components["schemas"]["PatientDemographicsSummary"];
            /** Document Limit Per Encounter */
            document_limit_per_encounter: number;
            /**
             * Documented Diagnoses
             * @default []
             */
            documented_diagnoses?: components["schemas"]["HistoricalFact"][];
            /** Encounter Limit */
            encounter_limit: number;
            /**
             * Encounters Truncated
             * @default false
             */
            encounters_truncated?: boolean;
            /**
             * Has History
             * @default false
             */
            has_history?: boolean;
            /**
             * Investigations
             * @default []
             */
            investigations?: components["schemas"]["HistoricalFact"][];
            /**
             * Medications
             * @default []
             */
            medications?: components["schemas"]["HistoricalFact"][];
            /**
             * Patient Id
             * Format: uuid
             */
            patient_id: string;
            /**
             * Prior Encounters
             * @default []
             */
            prior_encounters?: components["schemas"]["PatientHistoryItem"][];
            /**
             * Retrieved At
             * Format: date-time
             */
            retrieved_at: string;
        };
        /**
         * PatientHistoryItem
         * @description One prior encounter, with provenance for every fact it carries.
         */
        PatientHistoryItem: {
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /**
             * Documents
             * @default []
             */
            documents?: components["schemas"]["HistoryDocument"][];
            /**
             * Documents Truncated
             * @default false
             */
            documents_truncated?: boolean;
            /**
             * Encounter Id
             * Format: uuid
             */
            encounter_id: string;
            /** Intake Fields */
            intake_fields?: {
                [key: string]: unknown;
            };
            /** Intake Id */
            intake_id?: string | null;
            /** Reason */
            reason: string;
        };
        /** PatientIdentifyRequest */
        PatientIdentifyRequest: {
            identity: components["schemas"]["PatientIdentity"];
        };
        /** PatientIdentifyResponse */
        PatientIdentifyResponse: {
            match: components["schemas"]["PatientMatchResult"];
        };
        /**
         * PatientIdentity
         * @description The identifiers supplied to identify a patient.
         *
         *     Only identifiers that already exist on ``Patient`` are accepted. No
         *     sensitive identifier is invented to improve matching.
         */
        PatientIdentity: {
            /** Date Of Birth */
            date_of_birth?: string | null;
            /** Email */
            email?: string | null;
            /** First Name */
            first_name?: string | null;
            /** Last Name */
            last_name?: string | null;
            /** Phone Number */
            phone_number?: string | null;
        };
        /**
         * PatientMatchCandidate
         * @description One patient considered by the matcher, with its evidence.
         */
        PatientMatchCandidate: {
            /**
             * Date Of Birth
             * Format: date
             */
            date_of_birth: string;
            /** First Name */
            first_name: string;
            /** Last Name */
            last_name: string;
            /** Matched Identifiers */
            matched_identifiers: string[];
            /** Mismatched Identifiers */
            mismatched_identifiers: string[];
            /**
             * Patient Id
             * Format: uuid
             */
            patient_id: string;
        };
        /**
         * PatientMatchResult
         * @description The explicit matching result consumed by downstream workflow decisions.
         *
         *     Internal matching scores are deliberately not exposed: the downstream
         *     decision needs a status and auditable evidence, not a number.
         */
        PatientMatchResult: {
            /**
             * Candidates
             * @default []
             */
            candidates?: components["schemas"]["PatientMatchCandidate"][];
            /** Reason */
            reason: string;
            status: components["schemas"]["PatientMatchStatus"];
        };
        /**
         * PatientMatchStatus
         * @description Outcome of an identity attempt. ``AMBIGUOUS`` never implies ``MATCHED``.
         * @enum {string}
         */
        PatientMatchStatus: "matched" | "new" | "ambiguous";
        /**
         * PatientName
         * @description Just enough to label a row: never contact details (AUD-044).
         */
        PatientName: {
            /** First Name */
            first_name: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Last Name */
            last_name: string;
        };
        /** PatientNameList */
        PatientNameList: {
            /** Items */
            items: components["schemas"]["PatientName"][];
        };
        /**
         * PatientPublic
         * @description Public representation of a patient.
         */
        PatientPublic: {
            /** Address */
            address: string | null;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /**
             * Date Of Birth
             * Format: date
             */
            date_of_birth: string;
            /** Email */
            email: string | null;
            /** First Name */
            first_name: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Last Name */
            last_name: string;
            /** Phone Number */
            phone_number: string;
            /**
             * Sex
             * @enum {string}
             */
            sex: "male" | "female" | "other" | "unspecified";
            /**
             * Updated At
             * Format: date-time
             */
            updated_at: string;
            /** Version */
            version: number;
        };
        /** PatientTaskPublic */
        PatientTaskPublic: {
            /**
             * Action Execution Id
             * Format: uuid
             */
            action_execution_id: string;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Description */
            description: string;
            /** Due At */
            due_at: string | null;
            /**
             * Encounter Id
             * Format: uuid
             */
            encounter_id: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /**
             * Patient Id
             * Format: uuid
             */
            patient_id: string;
            status: components["schemas"]["PatientTaskStatus"];
            /** Title */
            title: string;
            /**
             * Updated At
             * Format: date-time
             */
            updated_at: string;
            /**
             * Workflow Id
             * Format: uuid
             */
            workflow_id: string;
        };
        /**
         * PatientTaskStatus
         * @description Lifecycle of a patient task created by the action engine.
         *
         *     Phase 8 only creates ``open`` tasks. ``completed`` and ``cancelled``
         *     exist so the column is a real status, not a boolean. No transition
         *     API is provided in this phase.
         * @enum {string}
         */
        PatientTaskStatus: "open" | "completed" | "cancelled";
        /**
         * PatientUpdate
         * @description Partial update of a patient's demographic/contact information (AUD-045).
         *
         *     Only the fields the caller sends change: an omitted field is left alone,
         *     an explicit ``null`` clears an optional field (email, address), and the
         *     required fields can never be cleared. ``version`` is the version the edit
         *     was made against (AUD-050); a stale one is a 409.
         */
        PatientUpdate: {
            /** Address */
            address?: string | null;
            /** Date Of Birth */
            date_of_birth?: string | null;
            /** Email */
            email?: string | null;
            /** First Name */
            first_name?: string | null;
            /** Last Name */
            last_name?: string | null;
            /** Phone Number */
            phone_number?: string | null;
            /** Sex */
            sex?: string | null;
            /** Version */
            version: number;
        };
        /**
         * PaymentCreate
         * @description Payload for posting a payment against an invoice.
         *
         *     ``amount_minor`` is validated against the outstanding balance by the
         *     service (which holds the invoice row lock), not here, because the check
         *     depends on data this payload cannot see.
         */
        PaymentCreate: {
            /** Amount Minor */
            amount_minor: number;
            method: components["schemas"]["PaymentMethod"];
            /** Paid At */
            paid_at?: string | null;
            /** Reference */
            reference?: string | null;
        };
        /**
         * PaymentMethod
         * @description How a recorded payment was settled.
         *
         *     ``insurance`` records a third-party settlement posted against the invoice;
         *     MediFlow does not model claims, adjudication, or remittances.
         * @enum {string}
         */
        PaymentMethod: "cash" | "card" | "bank_transfer" | "insurance" | "other";
        /**
         * PaymentPublic
         * @description Public representation of one posted payment.
         */
        PaymentPublic: {
            /** Amount Minor */
            amount_minor: number;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /**
             * Invoice Id
             * Format: uuid
             */
            invoice_id: string;
            method: components["schemas"]["PaymentMethod"];
            /**
             * Paid At
             * Format: date-time
             */
            paid_at: string;
            /**
             * Recorded By Id
             * Format: uuid
             */
            recorded_by_id: string;
            /** Reference */
            reference: string | null;
        };
        /**
         * PreVisitSummary
         * @description One generated pre-visit summary: persisted columns plus content.
         *
         *     Explicit response schema - the raw JSONB payload is never returned to a
         *     caller. Rows are append-only; regenerating produces a new row.
         */
        PreVisitSummary: {
            /** Assertion Lexicon Version */
            assertion_lexicon_version?: string | null;
            /** Correlation Id */
            correlation_id?: string | null;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /**
             * Created By Id
             * Format: uuid
             */
            created_by_id: string;
            /** Encounter Id */
            encounter_id?: string | null;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Llm Model */
            llm_model?: string | null;
            /** Llm Provider */
            llm_provider?: string | null;
            /**
             * Patient Id
             * Format: uuid
             */
            patient_id: string;
            payload: components["schemas"]["PreVisitSummaryPayload"];
            /** Prompt Sha256 */
            prompt_sha256?: string | null;
            /** Prompt Version */
            prompt_version?: string | null;
            /** Version */
            version: number;
        };
        /**
         * PreVisitSummaryPayload
         * @description The immutable content of a generated summary.
         *
         *     This is what goes in the JSONB column. It is a clinical record, not a log,
         *     and is only ever read through the explicit response schema.
         */
        PreVisitSummaryPayload: {
            /**
             * Claims
             * @default []
             */
            claims?: components["schemas"]["SummaryClaim"][];
            /**
             * Conflicts
             * @default []
             */
            conflicts?: components["schemas"]["SummaryConflict"][];
            /**
             * Dropped Claims
             * @default []
             */
            dropped_claims?: components["schemas"]["SummaryClaim"][];
            /**
             * Facts
             * @default []
             */
            facts?: components["schemas"]["HistoricalFact"][];
            /**
             * Gaps
             * @default []
             */
            gaps?: components["schemas"]["InformationGap"][];
            generation_status: components["schemas"]["GenerationStatus"];
            /**
             * Has History
             * @default false
             */
            has_history?: boolean;
            history_bounds: components["schemas"]["HistoryBounds"];
            /** Narrative */
            narrative?: string | null;
            /**
             * Sections
             * @default []
             */
            sections?: components["schemas"]["PreVisitSummarySection"][];
            /**
             * Withheld Narrative Sentences
             * @default 0
             */
            withheld_narrative_sentences?: number;
        };
        /**
         * PreVisitSummaryRequest
         * @description Generate a pre-visit summary for one patient.
         */
        PreVisitSummaryRequest: {
            /** Created From */
            created_from?: string | null;
            /** Created To */
            created_to?: string | null;
            /** Encounter Id */
            encounter_id?: string | null;
            /**
             * Encounter Limit
             * @default 20
             */
            encounter_limit?: number;
            /** Intake Session Id */
            intake_session_id?: string | null;
            /**
             * Patient Id
             * Format: uuid
             */
            patient_id: string;
        };
        /**
         * PreVisitSummarySection
         * @description One part of the summary narrative, with its provenance.
         */
        PreVisitSummarySection: {
            /**
             * Citation Ids
             * @default []
             */
            citation_ids?: string[];
            /** Name */
            name: string;
            /**
             * Patient Source Ids
             * @default []
             */
            patient_source_ids?: string[];
            provenance: components["schemas"]["FieldProvenance"];
            /**
             * Text
             * @default
             */
            text?: string;
        };
        /**
         * ProposalDecision
         * @description An immutable record of one clinician decision on one proposal.
         *
         *     Deliberately an append-only *event* rather than a status overwrite: the
         *     proposal's status is a projection for fast reads, while this object is what
         *     lets you reconstruct what the clinician was actually shown, what evidence
         *     backed it, who reviewed it, and why they decided as they did.
         */
        ProposalDecision: {
            /** Correlation Id */
            correlation_id?: string | null;
            /**
             * Decided At
             * Format: date-time
             */
            decided_at: string;
            /**
             * Decided By
             * Format: uuid
             */
            decided_by: string;
            decision: components["schemas"]["ProposalStatus"];
            /** Decision Reason */
            decision_reason?: string | null;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Modification */
            modification?: string | null;
            /**
             * Proposal Id
             * Format: uuid
             */
            proposal_id: string;
            proposal_snapshot: components["schemas"]["ClinicalProposal"];
            /** Proposal Version */
            proposal_version: number;
        };
        /**
         * ProposalDecisionRequest
         * @description A clinician's decision submission.
         *
         *     ``expected_version`` is the optimistic-concurrency guard: the decision is
         *     applied only if the proposal still carries that version, so a decision made
         *     against a stale view can never silently overwrite another clinician's.
         */
        ProposalDecisionRequest: {
            decision: components["schemas"]["ProposalStatus"];
            /** Decision Reason */
            decision_reason?: string | null;
            /** Expected Version */
            expected_version: number;
            /** Modification */
            modification?: string | null;
        };
        /**
         * ProposalDecisionResponse
         * @description What a decision returns: the updated projection plus the recorded event.
         *
         *     The projection is what the UI reads next; the decision is the immutable
         *     history entry. Both are exposed so the caller can confirm exactly what was
         *     written without reaching for the mutable row later.
         */
        ProposalDecisionResponse: {
            decision: components["schemas"]["ProposalDecision"];
            proposal: components["schemas"]["ClinicalProposal"];
        };
        /**
         * ProposalKind
         * @description What *kind* of workflow action is being proposed.
         *
         *     The taxonomy is deliberately limited to review/confirmation work. There is
         *     no member for diagnosis, prescribing, dosage or treatment, so a proposal of
         *     that kind cannot be represented at all - the boundary is structural rather
         *     than a string check.
         * @enum {string}
         */
        ProposalKind: "review_medication_list" | "confirm_missing_information" | "reconcile_conflicting_records" | "confirm_during_visit" | "other_workflow_review";
        /**
         * ProposalProvenance
         * @description Which model produced this proposal, and under which contract versions.
         *
         *     Establishes reproducibility of a generation. Never holds secrets or API
         *     keys - only identifying metadata about the generation.
         */
        ProposalProvenance: {
            /** Assertion Lexicon Version */
            assertion_lexicon_version?: string | null;
            /** Llm Model */
            llm_model?: string | null;
            /** Llm Provider */
            llm_provider?: string | null;
            /** Prompt Sha256 */
            prompt_sha256?: string | null;
            /** Prompt Version */
            prompt_version?: string | null;
            /** Proposal Schema Version */
            proposal_schema_version?: string | null;
        };
        /**
         * ProposalStatus
         * @description Lifecycle of one proposal.
         *
         *     ``PROPOSED`` is the only non-terminal state. A decision moves the proposal
         *     to exactly one terminal status, and a terminal status accepts nothing -
         *     ``ACCEPTED -> REJECTED`` is not possible. History is never rewritten; a new
         *     decision on a decided proposal would require a new proposal.
         * @enum {string}
         */
        ProposalStatus: "proposed" | "accepted" | "modified" | "rejected";
        /** ProtectedMessage */
        ProtectedMessage: {
            /** Message */
            message: string;
        };
        /** RankedPassagePublic */
        RankedPassagePublic: {
            /** Category */
            category: string;
            /** Chunk Id */
            chunk_id: string;
            /** Department */
            department: string;
            /** Document Id */
            document_id: string;
            /** Document Type */
            document_type: string;
            /** Effective Date */
            effective_date: string;
            /** Final Rank */
            final_rank: number;
            /** Fusion Score */
            fusion_score: number;
            /** Lexical Rank */
            lexical_rank: number | null;
            /** Lexical Score */
            lexical_score: number | null;
            /** Rerank Score */
            rerank_score: number | null;
            /** Section */
            section: string;
            /** Semantic Rank */
            semantic_rank: number | null;
            /** Semantic Score */
            semantic_score: number | null;
            /** Source */
            source: string;
            /** Source Reference */
            source_reference: string;
            /** Tags */
            tags: string[];
            /** Text */
            text: string;
            /** Title */
            title: string;
            /** Version */
            version: string;
        };
        /** RetrievalMetadataPublic */
        RetrievalMetadataPublic: {
            /**
             * Below Threshold Count
             * @default 0
             */
            below_threshold_count?: number;
            /** Candidate K */
            candidate_k: number;
            /** Degraded */
            degraded: boolean;
            /** Embedding Dimension */
            embedding_dimension: number;
            /** Embedding Model */
            embedding_model: string;
            /** Evidence Found */
            evidence_found: boolean;
            /** Failed Backend */
            failed_backend: string | null;
            /** Final Result Count */
            final_result_count: number;
            /** Fused Candidate Count */
            fused_candidate_count: number;
            /** Latency Ms */
            latency_ms: number;
            /** Lexical Candidate Count */
            lexical_candidate_count: number;
            /** Min Rerank Score */
            min_rerank_score?: number | null;
            /** Query */
            query: string;
            /** Reranked */
            reranked: boolean;
            /** Reranker Model */
            reranker_model: string | null;
            /** Retrieval Request Id */
            retrieval_request_id: string;
            /** Rrf K */
            rrf_k: number;
            /** Semantic Candidate Count */
            semantic_candidate_count: number;
            /** Strategy */
            strategy: string;
            /** Top K */
            top_k: number;
        };
        /**
         * ReviewDecision
         * @description The only two decisions a human reviewer may return (spec Section
         *     13). Shared between the API schema layer and the graph/node layer so
         *     there is exactly one definition of a valid decision.
         * @enum {string}
         */
        ReviewDecision: "approve" | "reject";
        /**
         * SummaryClaim
         * @description One generated claim, together with how well the evidence supports it.
         *
         *     Only claims whose ``verdict`` is :attr:`FactVerdict.SUPPORTED` are ever
         *     presented as established clinical fact. Everything else is retained in
         *     ``dropped_claims`` with its verdict and reason so nothing is silently lost.
         */
        SummaryClaim: {
            /**
             * Evidence Refs
             * @default []
             */
            evidence_refs?: string[];
            field: components["schemas"]["ClaimedFactField"];
            /**
             * Provenance
             * @default []
             */
            provenance?: components["schemas"]["ClaimSource"][];
            /** Source Id */
            source_id?: string | null;
            /** @default unknown */
            status?: components["schemas"]["HistoricalFactStatus"];
            /** Value */
            value: string;
            verdict: components["schemas"]["FactVerdict"];
            verdict_reason: components["schemas"]["VerdictReason"];
        };
        /**
         * SummaryConflict
         * @description Divergent values for one semantic field.
         *
         *     Deliberately carries **no** clinical explanation, reconciliation or
         *     preferred value beyond simple temporal ordering: the application reports
         *     the divergence, it does not practise medicine.
         */
        SummaryConflict: {
            /** Field */
            field: string;
            /** Newer Value */
            newer_value?: string | null;
            /** Older Value */
            older_value?: string | null;
            /**
             * Provenance
             * @default []
             */
            provenance?: components["schemas"]["ClaimSource"][];
            /** @default value_conflict */
            reason?: components["schemas"]["VerdictReason"];
            /**
             * Source Dates
             * @default []
             */
            source_dates?: (string | null)[];
            /** Values */
            values: string[];
        };
        /**
         * SymptomIntake
         * @description Structured patient-reported reason for the visit.
         */
        SymptomIntake: {
            /** Chief Concern */
            chief_concern: string;
            /**
             * Symptoms
             * @default []
             */
            symptoms?: components["schemas"]["SymptomReport"][];
        };
        /**
         * SymptomReport
         * @description One patient-reported symptom, recorded only as stated.
         *
         *     Every optional field stays ``None`` unless the patient explicitly
         *     provided it. The model never infers severity, location or associated
         *     symptoms.
         */
        SymptomReport: {
            /**
             * Description
             * @default
             */
            description?: string;
            /** Duration */
            duration?: string | null;
            /** Name */
            name: string;
            /** Onset */
            onset?: string | null;
            /**
             * Patient Stated Associated Symptoms
             * @default []
             */
            patient_stated_associated_symptoms?: string[];
            /**
             * Patient Stated Concerns
             * @default []
             */
            patient_stated_concerns?: string[];
            /** Severity */
            severity?: string | null;
        };
        /**
         * Token
         * @description Response body returned on successful login.
         */
        Token: {
            /** Access Token */
            access_token: string;
            /**
             * Token Type
             * @default bearer
             */
            token_type?: string;
        };
        /**
         * TransferIntakeToEncounterRequest
         * @description Explicit link of a completed interview to one encounter's IntakeRecord.
         *
         *     Completing the interview never creates this link. The clinician must name
         *     the target encounter; the server refuses cross-patient and silent creates.
         */
        TransferIntakeToEncounterRequest: {
            /**
             * Encounter Id
             * Format: uuid
             */
            encounter_id: string;
        };
        /**
         * TransferIntakeToEncounterResponse
         * @description Result of an explicit interview → encounter intake transfer.
         */
        TransferIntakeToEncounterResponse: {
            /**
             * Encounter Id
             * Format: uuid
             */
            encounter_id: string;
            /**
             * Intake Record Id
             * Format: uuid
             */
            intake_record_id: string;
            /**
             * Patient Id
             * Format: uuid
             */
            patient_id: string;
            /**
             * Replayed
             * @default false
             */
            replayed?: boolean;
            /**
             * Session Id
             * Format: uuid
             */
            session_id: string;
            view: components["schemas"]["IntakeStateView"];
        };
        /**
         * UserCreate
         * @description Payload for creating a new user account.
         *
         *     The password is a NEW password, so the full strength policy applies
         *     (``app.security.password.check_new_password``). Login does not use this
         *     schema and never applies that policy.
         */
        UserCreate: {
            /**
             * Email
             * Format: email
             */
            email: string;
            /** Full Name */
            full_name: string;
            /**
             * Password
             * @description At least 10 characters and at most 72 bytes when UTF-8 encoded, with at least one letter and one digit. Common passwords and passwords containing the email address's name are rejected.
             */
            password: string;
            role: components["schemas"]["UserRole"];
        };
        /**
         * UserPublic
         * @description Public representation of a user — never includes the password hash.
         */
        UserPublic: {
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /**
             * Email
             * Format: email
             */
            email: string;
            /** Full Name */
            full_name: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Is Active */
            is_active: boolean;
            role: components["schemas"]["UserRole"];
        };
        /**
         * UserRole
         * @description The set of roles supported by MediFlow.
         *
         *     Exactly two roles exist: ``doctor`` and ``admin``. Additional roles
         *     (e.g. nurse, receptionist) will be introduced in later phases only if
         *     the roadmap document explicitly requires them.
         * @enum {string}
         */
        UserRole: "doctor" | "admin";
        /** ValidationError */
        ValidationError: {
            /** Context */
            ctx?: Record<string, never>;
            /** Input */
            input?: unknown;
            /** Location */
            loc: (string | number)[];
            /** Message */
            msg: string;
            /** Error Type */
            type: string;
        };
        /**
         * VerdictReason
         * @description Why a verdict was reached. One code per cascade step, so two steps can
         *     never silently overlap.
         * @enum {string}
         */
        VerdictReason: "override" | "S3" | "U1" | "S1" | "S2" | "U2" | "U3" | "U4" | "U5" | "U6" | "value_conflict" | "polarity" | "supported";
        /**
         * WorkflowActionExecutionPublic
         * @description Action outcome. Clinical free text stays on the resource, not here.
         */
        WorkflowActionExecutionPublic: {
            action_type: components["schemas"]["WorkflowActionType"];
            /** Alternative Slots */
            alternative_slots?: components["schemas"]["AlternativeSlot"][];
            /** Completed At */
            completed_at?: string | null;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /**
             * Encounter Id
             * Format: uuid
             */
            encounter_id: string;
            /** Error Code */
            error_code?: string | null;
            /** Error Message */
            error_message?: string | null;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /**
             * Patient Id
             * Format: uuid
             */
            patient_id: string;
            /** Resource Id */
            resource_id?: string | null;
            /** Resource Type */
            resource_type?: string | null;
            /** Started At */
            started_at?: string | null;
            status: components["schemas"]["WorkflowActionStatus"];
            /**
             * Workflow Id
             * Format: uuid
             */
            workflow_id: string;
        };
        /**
         * WorkflowActionStatus
         * @description Lifecycle of one action execution.
         *
         *     Valid transitions live in ``app.workflow_actions.transitions``:
         *         pending  -> running
         *         running  -> succeeded
         *         running  -> failed
         *         failed   -> running   (retry only when no side effect was stored)
         *     ``succeeded`` is terminal.
         * @enum {string}
         */
        WorkflowActionStatus: "pending" | "running" | "succeeded" | "failed";
        /**
         * WorkflowActionType
         * @description Closed set of deterministic workflow actions.
         *
         *     Unknown values are rejected at the API boundary and again by the
         *     dispatcher. There is no path from free text or model output to a handler.
         * @enum {string}
         */
        WorkflowActionType: "create_follow_up_appointment" | "create_patient_task" | "generate_patient_communication_draft";
        /**
         * WorkflowPublic
         * @description Public representation of a workflow's orchestration status.
         */
        WorkflowPublic: {
            /** Clinical Document Id */
            clinical_document_id?: string | null;
            /** Current Revision Id */
            current_revision_id?: string | null;
            /** Current Stage */
            current_stage: string | null;
            documentation_draft?: components["schemas"]["DocumentationDraftPublic"] | null;
            /**
             * Encounter Id
             * Format: uuid
             */
            encounter_id: string;
            knowledge_evidence?: components["schemas"]["KnowledgeEvidencePublic"] | null;
            /**
             * Max Regeneration Attempts
             * @default 2
             */
            max_regeneration_attempts?: number;
            /**
             * Needs Reconciliation
             * @default false
             */
            needs_reconciliation?: boolean;
            pending_review?: components["schemas"]["HumanReviewRequestPublic"] | null;
            /**
             * Regeneration Attempt
             * @default 0
             */
            regeneration_attempt?: number;
            /**
             * Regeneration Limit Reached
             * @default false
             */
            regeneration_limit_reached?: boolean;
            status: components["schemas"]["WorkflowStatus"];
            /** Updated At */
            updated_at: string | null;
            /**
             * Workflow Id
             * Format: uuid
             */
            workflow_id: string;
        };
        /**
         * WorkflowResumeRequest
         * @description Payload for a human reviewer's decision on a paused workflow (spec
         *     Section 13). ``rejection_reason`` is required when rejecting (enforced
         *     in ``WorkflowOrchestrationService``, mirroring the Phase 2
         *     ``ClinicalDocumentService.reject`` requirement).
         */
        WorkflowResumeRequest: {
            decision: components["schemas"]["ReviewDecision"];
            /**
             * Expected Regeneration Attempt
             * @default 0
             */
            expected_regeneration_attempt?: number;
            /**
             * Regenerate
             * @default false
             */
            regenerate?: boolean;
            /** Rejection Reason */
            rejection_reason?: string | null;
        };
        /**
         * WorkflowStartRequest
         * @description Payload to start a Phase 3 workflow for an existing encounter.
         */
        WorkflowStartRequest: {
            /**
             * Encounter Id
             * Format: uuid
             */
            encounter_id: string;
        };
        /**
         * WorkflowStatus
         * @description Stable, API-facing orchestration status (spec Section 22).
         *
         *     ``CREATED``/``RUNNING`` are included for completeness/documentation —
         *     Phase 3's mocked nodes execute synchronously and instantly, so a
         *     workflow observed via the API is virtually always already
         *     ``WAITING_FOR_HUMAN_REVIEW`` or a terminal status by the time a
         *     response is built. Later phases with genuinely long-running nodes
         *     (real LLM calls, real retrieval) may observe these intermediate
         *     values more often.
         * @enum {string}
         */
        WorkflowStatus: "created" | "running" | "waiting_for_human_review" | "completed" | "rejected" | "failed";
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type $defs = Record<string, never>;
export interface operations {
    admin_ping_api_v1_admin_ping_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProtectedMessage"];
                };
            };
        };
    };
    list_appointments_api_v1_appointments_get: {
        parameters: {
            query?: {
                doctor_id?: string | null;
                patient_id?: string | null;
                limit?: number;
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_AppointmentPublic_"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    create_appointment_api_v1_appointments_post: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["AppointmentCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AppointmentPublic"];
                };
            };
            /** @description appointment_overlap: terminal conflict with a scheduled appointment. Idempotency conflicts retain their existing distinct error codes. */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
            /** @description transaction_retryable: the appointment transaction was rolled back. The caller may explicitly resubmit the same payload in a fresh transaction, preserving the same Idempotency-Key when supplied. The server does not automatically retry. */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_appointment_api_v1_appointments__appointment_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                appointment_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AppointmentPublic"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    update_appointment_status_api_v1_appointments__appointment_id__status_patch: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path: {
                appointment_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["AppointmentStatusUpdate"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_audit_events_api_v1_audit_events_get: {
        parameters: {
            query?: {
                entity_type?: string | null;
                entity_id?: string | null;
                actor_id?: string | null;
                occurred_from?: string | null;
                occurred_to?: string | null;
                limit?: number;
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_AuditEventPublic_"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    export_audit_events_api_v1_audit_events_export_get: {
        parameters: {
            query?: {
                format?: "csv" | "json";
                entity_type?: string | null;
                entity_id?: string | null;
                actor_id?: string | null;
                occurred_from?: string | null;
                occurred_to?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    login_api_v1_auth_login_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/x-www-form-urlencoded": components["schemas"]["Body_login_api_v1_auth_login_post"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Token"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    logout_api_v1_auth_logout_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
        };
    };
    logout_everywhere_api_v1_auth_logout_all_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
        };
    };
    exchange_oidc_id_token_api_v1_auth_oidc_exchange_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["OidcExchangeRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Token"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    register_api_v1_auth_register_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["UserCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["UserPublic"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_clinical_documents_scoped_api_v1_clinical_documents_get: {
        parameters: {
            query?: {
                status_filter?: components["schemas"]["ClinicalDocumentStatus"] | null;
                limit?: number;
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_ClinicalDocumentPublic_"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_clinical_document_api_v1_clinical_documents__document_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                document_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ClinicalDocumentPublic"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    update_clinical_document_api_v1_clinical_documents__document_id__patch: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path: {
                document_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ClinicalDocumentUpdate"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    finalize_clinical_document_api_v1_clinical_documents__document_id__finalize_post: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path: {
                document_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ClinicalDocumentTransition"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    reject_clinical_document_api_v1_clinical_documents__document_id__reject_post: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path: {
                document_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ClinicalDocumentReject"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    reopen_clinical_document_api_v1_clinical_documents__document_id__reopen_post: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path: {
                document_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ClinicalDocumentTransition"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    submit_clinical_document_api_v1_clinical_documents__document_id__submit_post: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path: {
                document_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ClinicalDocumentTransition"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_proposals_api_v1_clinical_proposals_get: {
        parameters: {
            query: {
                patient_id: string;
                encounter_id?: string | null;
                status?: string | null;
                limit?: number;
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_ClinicalProposal_"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    generate_proposals_api_v1_clinical_proposals_post: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ClinicalProposalGenerateRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_proposal_api_v1_clinical_proposals__proposal_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                proposal_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ClinicalProposal"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    decide_on_proposal_api_v1_clinical_proposals__proposal_id__decision_post: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path: {
                proposal_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ProposalDecisionRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProposalDecisionResponse"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_proposal_decisions_api_v1_clinical_proposals__proposal_id__decisions_get: {
        parameters: {
            query?: {
                limit?: number;
                offset?: number;
            };
            header?: never;
            path: {
                proposal_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_ProposalDecision_"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_communication_drafts_api_v1_communication_drafts_get: {
        parameters: {
            query?: {
                limit?: number;
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_CommunicationDraftPublic_"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_communication_draft_api_v1_communication_drafts__draft_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                draft_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CommunicationDraftPublic"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_counselling_sessions_api_v1_counselling_sessions_get: {
        parameters: {
            query: {
                patient_id: string;
                category?: components["schemas"]["CounsellingCategory"] | null;
                limit?: number;
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_CounsellingSessionPublic_"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    record_counselling_session_api_v1_counselling_sessions_post: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["CounsellingSessionCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_counselling_session_api_v1_counselling_sessions__session_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                session_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CounsellingSessionPublic"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    update_counselling_session_api_v1_counselling_sessions__session_id__patch: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path: {
                session_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["CounsellingSessionUpdate"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    doctor_ping_api_v1_doctor_ping_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProtectedMessage"];
                };
            };
        };
    };
    list_encounters_api_v1_encounters_get: {
        parameters: {
            query?: {
                patient_id?: string | null;
                doctor_id?: string | null;
                status_filter?: components["schemas"]["EncounterStatus"] | null;
                limit?: number;
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_EncounterPublic_"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    create_encounter_api_v1_encounters_post: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["EncounterCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_encounter_api_v1_encounters__encounter_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                encounter_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["EncounterPublic"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_clinical_documents_api_v1_encounters__encounter_id__clinical_documents_get: {
        parameters: {
            query?: {
                limit?: number;
                offset?: number;
            };
            header?: never;
            path: {
                encounter_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_ClinicalDocumentPublic_"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    create_clinical_document_api_v1_encounters__encounter_id__clinical_documents_post: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path: {
                encounter_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ClinicalDocumentCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_intake_records_api_v1_encounters__encounter_id__intake_records_get: {
        parameters: {
            query?: {
                limit?: number;
                offset?: number;
            };
            header?: never;
            path: {
                encounter_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_IntakeRecordPublic_"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    create_intake_record_api_v1_encounters__encounter_id__intake_records_post: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path: {
                encounter_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["IntakeRecordCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_intake_record_api_v1_encounters__encounter_id__intake_records__intake_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                encounter_id: string;
                intake_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["IntakeRecordPublic"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    update_intake_record_api_v1_encounters__encounter_id__intake_records__intake_id__patch: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path: {
                encounter_id: string;
                intake_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["IntakeRecordUpdate"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    update_encounter_status_api_v1_encounters__encounter_id__status_patch: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path: {
                encounter_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["EncounterStatusUpdate"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_encounter_workflow_api_v1_encounters__encounter_id__workflow_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                encounter_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["WorkflowPublic"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    health_check_api_v1_health_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HealthResponse"];
                };
            };
        };
    };
    list_invoices_api_v1_invoices_get: {
        parameters: {
            query: {
                patient_id: string;
                invoice_status?: components["schemas"]["InvoiceStatus"] | null;
                limit?: number;
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_InvoicePublic_"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    create_invoice_api_v1_invoices_post: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["InvoiceCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_invoice_api_v1_invoices__invoice_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                invoice_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["InvoicePublic"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    issue_invoice_api_v1_invoices__invoice_id__issue_post: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path: {
                invoice_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_invoice_lines_api_v1_invoices__invoice_id__lines_get: {
        parameters: {
            query?: {
                limit?: number;
                offset?: number;
            };
            header?: never;
            path: {
                invoice_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_InvoiceLinePublic_"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_invoice_payments_api_v1_invoices__invoice_id__payments_get: {
        parameters: {
            query?: {
                limit?: number;
                offset?: number;
            };
            header?: never;
            path: {
                invoice_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_PaymentPublic_"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    post_payment_api_v1_invoices__invoice_id__payments_post: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path: {
                invoice_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["PaymentCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    void_invoice_api_v1_invoices__invoice_id__void_post: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path: {
                invoice_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    knowledge_health_api_v1_knowledge_health_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["KnowledgeHealthResponse"];
                };
            };
        };
    };
    retrieve_knowledge_api_v1_knowledge_retrieve_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["KnowledgeRetrieveRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["KnowledgeRetrieveResponse"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_medications_api_v1_medication_records_get: {
        parameters: {
            query: {
                patient_id: string;
                medication_status?: components["schemas"]["MedicationStatus"] | null;
                limit?: number;
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_MedicationRecordPublic_"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    record_medication_api_v1_medication_records_post: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["MedicationRecordCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_medication_api_v1_medication_records__record_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                record_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MedicationRecordPublic"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    update_medication_api_v1_medication_records__record_id__patch: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path: {
                record_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["MedicationRecordUpdate"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    process_metrics_api_v1_metrics_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
        };
    };
    prometheus_metrics_api_v1_metrics_prometheus_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "text/plain": string;
                };
            };
        };
    };
    get_patient_file_api_v1_patient_files__file_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                file_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["PatientFilePublic"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    delete_patient_file_api_v1_patient_files__file_id__delete: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path: {
                file_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    download_patient_file_api_v1_patient_files__file_id__content_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                file_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    start_intake_api_v1_patient_intake_post: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["IntakeStartRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    identify_patient_api_v1_patient_intake_identify_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["PatientIdentifyRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["PatientIdentifyResponse"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_intake_state_api_v1_patient_intake__session_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                session_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["IntakeStateView"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    abandon_intake_api_v1_patient_intake__session_id__abandon_post: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path: {
                session_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["IntakeStateView"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    submit_answer_api_v1_patient_intake__session_id__answers_post: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path: {
                session_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["IntakeAnswerRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["IntakeStateView"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    complete_intake_api_v1_patient_intake__session_id__complete_post: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path: {
                session_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["IntakeStateView"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    decline_question_api_v1_patient_intake__session_id__decline_post: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path: {
                session_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["IntakeDeclineRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["IntakeStateView"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    submit_demographics_api_v1_patient_intake__session_id__demographics_post: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path: {
                session_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Demographics"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["IntakeStateView"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_patient_history_api_v1_patient_intake__session_id__history_get: {
        parameters: {
            query?: {
                encounter_limit?: number;
                created_from?: string | null;
                created_to?: string | null;
            };
            header?: never;
            path: {
                session_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["PatientHistory"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    request_next_question_api_v1_patient_intake__session_id__next_question_post: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path: {
                session_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["IntakeStateView"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    submit_symptoms_api_v1_patient_intake__session_id__symptoms_post: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path: {
                session_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SymptomIntake"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["IntakeStateView"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    transfer_intake_to_encounter_api_v1_patient_intake__session_id__transfer_to_encounter_post: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path: {
                session_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["TransferIntakeToEncounterRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TransferIntakeToEncounterResponse"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_patient_tasks_api_v1_patient_tasks_get: {
        parameters: {
            query?: {
                limit?: number;
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_PatientTaskPublic_"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_patient_task_api_v1_patient_tasks__task_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                task_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["PatientTaskPublic"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_patients_api_v1_patients_get: {
        parameters: {
            query?: {
                search?: string | null;
                limit?: number;
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_PatientPublic_"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    create_patient_api_v1_patients_post: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["PatientCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_patient_names_api_v1_patients_names_get: {
        parameters: {
            query: {
                ids: string[];
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["PatientNameList"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_patient_api_v1_patients__patient_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                patient_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["PatientPublic"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    update_patient_api_v1_patients__patient_id__patch: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path: {
                patient_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["PatientUpdate"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_patient_files_api_v1_patients__patient_id__files_get: {
        parameters: {
            query?: {
                category?: components["schemas"]["PatientFileCategory"] | null;
                limit?: number;
                offset?: number;
            };
            header?: never;
            path: {
                patient_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_PatientFilePublic_"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    upload_patient_file_api_v1_patients__patient_id__files_post: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path: {
                patient_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "multipart/form-data": components["schemas"]["Body_upload_patient_file_api_v1_patients__patient_id__files_post"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_pre_visit_summaries_api_v1_pre_visit_summaries_get: {
        parameters: {
            query: {
                patient_id: string;
                limit?: number;
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_PreVisitSummary_"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    create_pre_visit_summary_api_v1_pre_visit_summaries_post: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["PreVisitSummaryRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_pre_visit_summary_api_v1_pre_visit_summaries__summary_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                summary_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["PreVisitSummary"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    usage_readiness_api_v1_ready_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: string;
                    };
                };
            };
        };
    };
    list_users_api_v1_users_get: {
        parameters: {
            query?: {
                role?: components["schemas"]["UserRole"] | null;
                search?: string | null;
                limit?: number;
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_UserPublic_"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    read_current_user_api_v1_users_me_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["UserPublic"];
                };
            };
        };
    };
    start_workflow_api_v1_workflows_post: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["WorkflowStartRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_workflow_api_v1_workflows__workflow_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                workflow_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["WorkflowPublic"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_workflow_actions_api_v1_workflows__workflow_id__actions_get: {
        parameters: {
            query?: {
                limit?: number;
                offset?: number;
            };
            header?: never;
            path: {
                workflow_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_WorkflowActionExecutionPublic_"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    execute_workflow_action_api_v1_workflows__workflow_id__actions_post: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path: {
                workflow_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["CreateFollowUpAppointmentRequest"] | components["schemas"]["CreatePatientTaskRequest"] | components["schemas"]["GenerateCommunicationDraftRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    reconcile_workflow_api_v1_workflows__workflow_id__reconcile_post: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path: {
                workflow_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    resume_workflow_api_v1_workflows__workflow_id__resume_post: {
        parameters: {
            query?: never;
            header?: {
                "Idempotency-Key"?: string | null;
            };
            path: {
                workflow_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["WorkflowResumeRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_workflow_revisions_api_v1_workflows__workflow_id__revisions_get: {
        parameters: {
            query?: {
                limit?: number;
                offset?: number;
            };
            header?: never;
            path: {
                workflow_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_DocumentRevisionPublic_"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
}
