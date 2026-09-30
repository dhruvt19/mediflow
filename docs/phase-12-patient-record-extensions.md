# Phase 12 - Patient Record Extensions

Status: implemented.

Phase 12 adds four capabilities to a patient's record without touching the
Phase 2 clinical workflow:

| # | Capability | Implementation |
|---|---|---|
| 1 | Structured medication history | `app/services/medication_record_service.py` |
| 2 | Patient file attachments | `app/services/patient_file_service.py` + `app/services/file_storage.py` |
| 3 | Patient billing | `app/services/billing_service.py` |
| 4 | Counselling history | `app/services/counselling_session_service.py` |

None of these is a diagnostic or prescribing surface. Nothing here orders,
recommends, adjudicates, or infers: each one records what a human stated and
keeps it attributable, scoped, and internally consistent.

---

## 1. What each capability is

### 1.1 Medication history

A patient's medications are a **first-class structured record**, not a
free-text note. Before this phase "medications" existed only as a
`current_medications` string inside `IntakeRecord.structured_fields` (JSONB):
it could not be searched, could not carry its own start/stop dates, and could
not say which medication an assertion was about.

`medication_records` stores `name`, `strength`, `dose`, `route`, `frequency`,
`indication`, `status`, `start_date`, `end_date`, `prescribed_by_id` and
`notes` as separate fields. Everything except `name` is optional, deliberately:
a real history entry is frequently partial, and a form or a schema that demands
a dose or a start date pushes staff into inventing one.

The lifecycle (`MedicationStatus`) is deliberately small:
`active`, `on_hold`, `stopped`, `completed`. `stopped` and `completed` are **not
terminal** - restarting a medication is a real clinical event and is recorded on
the *same* line, so the history reads as one medication rather than three.

MediFlow does not prescribe. There is no order state machine, no dispensing,
no dose checking and no drug vocabulary here.

### 1.2 Patient file attachments

`patient_files` is the *catalogue* of attachments (scanned prescription, lab
report, consent form, imaging report). The bytes live outside the database
behind `app.services.file_storage.FileStorage`; `LocalFileStorage` is the
filesystem implementation used today and an object store can replace it without
touching a service or an endpoint.

Three properties are enforced in the storage layer rather than left to callers:

- **Bounded writes.** The size ceiling is checked *while* the stream is
  consumed, so an oversized upload is rejected at the first chunk that breaks
  the ceiling - never after the whole object has been written.
- **Atomic visibility.** Bytes go to a temporary object and are moved into
  place with `os.replace` only once the stream is fully written and fsynced. A
  crash mid-upload cannot leave a half-written object that later looks
  complete.
- **No path comes from the client.** The stored name is a fresh UUID plus a
  sanitized extension, and the final path is resolved and asserted to be inside
  the storage root. A crafted `filename` cannot traverse out of the store; the
  client-supplied name is kept for display only.

Each row records `size_bytes` and a server-computed `sha256`, so a later
download can be verified against what was uploaded. The internal
`stored_filename` is deliberately absent from the API response.

The bytes are never parsed, never interpreted and never used as a source of
clinical facts - an uploaded document is data, not an instruction.

### 1.3 Billing

Three tables: `invoices`, `invoice_lines`, `payments`. Three rules hold
everywhere:

- **Money is an integer.** Every amount is a `BIGINT` minor-unit value (cents
  for USD) with an explicit `*_minor` name. Nothing does floating-point
  arithmetic on a value that ends up on a financial document.
- **The server owns the totals.** `subtotal`, `total` and `balance_due` are
  computed from the lines and the payments. No request body carries a total.
- **The trail is append-only.** Lines cannot change after issuance and payments
  cannot be edited or deleted. A correction is a void plus a new invoice, so a
  balance can always be re-derived by summing `payments`.

Invoice lifecycle (`InvoiceStatus`):

```text
draft -> issued -> partially_paid -> paid
  |        |            |
  +------> void <-------+   (only while nothing has been paid)
```

`paid` and `void` are terminal. A zero-amount invoice is issued as already
settled, because a payment must be strictly positive and such an invoice could
never otherwise leave `issued`.

Invoice numbers are human-readable and race-free: `invoices.sequence_number` is
a PostgreSQL `IDENTITY` column exposed as the derived property
`invoice_number` (`INV-000042`). A sequence - not a random or a computed value
- is what makes the number gapless under concurrent invoice creation.

### 1.4 Counselling history

`counselling_sessions` records one counselling conversation - medication
teaching, lifestyle advice, disease education, discharge instructions - and
what was observed about the patient's understanding at the end of it.

`counsellor_id` and `recorded_by_id` are separate foreign keys: the person who
delivered the session is frequently not the person who typed it up, and
conflating them would make the record claim something no one said.

`understanding` is a **recorded observation**, never an inference. MediFlow
never derives a patient's level of understanding from anything else in the
record. `follow_up_required` is an explicit human flag that must name what it is
for; nothing schedules the follow-up automatically.

---

## 2. Authorization

All four capabilities reuse the established patient boundary
(`app.services.patient_access.PatientAccessService`):

- an **admin** may work with any patient;
- a **doctor** may work only with a patient they have a documented care
  relationship with (an assigned encounter, or a non-cancelled appointment).

An unauthorized id raises the **same 404** as a missing one, so "does not
exist" and "exists but is not yours" are indistinguishable to a client.

Beyond that:

| Action | Who |
|---|---|
| Read / write medication history | admin, or doctor with a care relationship |
| Upload / list / download patient files | admin, or doctor with a care relationship |
| Delete a patient file | **admin only** (destructive and irreversible) |
| Raise, issue or void an invoice; record a payment | **admin only** |
| Read an invoice | admin, or doctor with a care relationship |
| Record a counselling session | admin, or doctor with a care relationship |
| Correct a counselling session | **its recorder, or an admin** (403 otherwise) |

Billing is financial data, not clinical data: writes sit behind the same role
that already owns patients and appointments. A counselling record is a signed
account of a conversation, so a third party silently rewriting it would destroy
its value as evidence - hence a 403 (not a 404) on that specific action, since
the caller has already proven they can see the record.

Every list endpoint takes a **required** `patient_id`. These capabilities are
patient-scoped by definition, and a global listing would need an authorization
rule of its own.

---

## 3. API surface

```text
POST   /api/v1/medication-records                     record an entry
GET    /api/v1/medication-records?patient_id=...      list (optional medication_status)
GET    /api/v1/medication-records/{id}                read one
PATCH  /api/v1/medication-records/{id}                correct one (partial)

POST   /api/v1/patients/{id}/files                    upload (multipart)
GET    /api/v1/patients/{id}/files                    list (optional category)
GET    /api/v1/patient-files/{id}                     metadata
GET    /api/v1/patient-files/{id}/content             download
DELETE /api/v1/patient-files/{id}                     remove (admin)

POST   /api/v1/invoices                               raise a draft with its lines
GET    /api/v1/invoices?patient_id=...                list (optional invoice_status)
GET    /api/v1/invoices/{id}                          read one
GET    /api/v1/invoices/{id}/lines                    its charges
GET    /api/v1/invoices/{id}/payments                 its settlements
POST   /api/v1/invoices/{id}/issue                    draft -> issued
POST   /api/v1/invoices/{id}/void                     void
POST   /api/v1/invoices/{id}/payments                 record a payment

POST   /api/v1/counselling-sessions                   record a session
GET    /api/v1/counselling-sessions?patient_id=...    list (optional category)
GET    /api/v1/counselling-sessions/{id}              read one
PATCH  /api/v1/counselling-sessions/{id}              correct one (partial)
```

Every mutation runs through `IdempotencyService` with the same
`Idempotency-Key` contract as Phase 2. The file upload's request fingerprint
includes the **SHA-256 of the uploaded bytes**, so replaying a key with the same
file returns the original result without storing a second copy, while replaying
it with a different file is rejected as a key reuse.

`GET /patient-files/{id}/content` is the one endpoint that commits its own
transaction. Every other write is committed by `IdempotencyService` as the
single boundary for a mutation, but a download is a *read* with no mutation to
be atomic with - and the access record must survive the request rather than be
rolled back when the session closes.

---

## 4. Concurrency

Payments are the only genuinely racy write here. `BillingService.post_payment`
takes a `SELECT ... FOR UPDATE` lock on the invoice row and re-reads the balance
from the `payments` rows (not the cached column) before deciding whether the
payment fits, so two concurrent payments cannot both spend the same remaining
balance. The database backstops that with
`ck_invoices_amount_paid_within_total`, which makes an over-payment impossible
even if a future caller bypasses the service.

`tests/test_billing.py::test_concurrent_payments_cannot_both_spend_the_balance`
drives two independent, really-committing transactions against the same invoice
and asserts exactly one succeeds.

---

## 5. Invariants enforced at the database

Application checks are pre-checks; these are the guarantee.

| Constraint | Rule |
|---|---|
| `medication_records_date_range` | `end_date >= start_date` when both are present |
| `counselling_sessions_duration_positive` | `duration_minutes > 0` |
| `invoice_lines_quantity_positive` | `quantity >= 1` |
| `invoice_lines_unit_price_nonnegative` | `unit_price_minor >= 0` |
| `invoice_lines_total_matches_quantity_price` | `line_total_minor = quantity * unit_price_minor` |
| `invoices_total_matches_parts` | `total_minor = subtotal_minor + tax_minor` |
| `invoices_amount_paid_within_total` | `0 <= amount_paid_minor <= total_minor` |
| `payments_amount_positive` | `amount_minor > 0` |
| `uq_patient_files_stored_filename` | one row describes at most one stored object |
| `uq_invoices_sequence_number` | invoice numbers are unique |

---

## 6. Configuration

| Setting | Default | Purpose |
|---|---|---|
| `FILE_STORAGE_ROOT` | `data/patient_files` | Root of the attachment blob store |
| `FILE_MAX_SIZE_BYTES` | `26214400` (25 MiB) | Per-file ceiling, enforced while streaming |
| `FILE_ALLOWED_CONTENT_TYPES` | PDF, Word, images, text/csv | Comma-separated allow-list |

The allow-list accepts content types *as declared* by the client. MediFlow does
not sniff or validate file contents, so it is a hygiene control, not a malware
boundary.

---

## 7. What is deliberately not implemented

- **Prescribing.** No orders, renewals, substitutions, dose checking, or drug
  vocabulary. The medication model records assertions only.
- **Claims and remittances.** `PaymentMethod.INSURANCE` records a third-party
  settlement posted against an invoice. MediFlow does not model claims,
  adjudication, or remittances.
- **Refunds.** A payment is always strictly positive; a refund is not modelled
  as a negative payment. A real correction happens outside the invoice.
- **Tax calculation.** `tax_minor` is supplied by the caller. Rates,
  jurisdictions and exemptions are a local accounting concern, and guessing
  them would put a wrong number on a financial document.
- **FX conversion.** One invoice carries one ISO 4217 currency.
- **File content scanning or extraction.** Attachments are opaque.
- **Global (cross-patient) listings and billing reports.** Each needs an
  authorization rule of its own.
- **Scheduling of counselling follow-ups.** The flag records intent; nothing
  acts on it.

---

## 8. Testing

Backend (`backend/tests/`): `test_medication_records.py`,
`test_patient_files.py`, `test_billing.py`, `test_counselling_sessions.py` -
covering totals, the invoice lifecycle, payment races, upload limits, traversal
attempts, orphaned-object cleanup, the follow-up rule, partial-update semantics,
and the IDOR/role boundaries.

Migrations are verified separately: `alembic upgrade head`, `alembic check`
(no drift between the ORM models and the hand-written migrations) and
`alembic downgrade base` all run clean against a scratch database. The test
suite builds its schema with `Base.metadata.create_all`, so it would never
exercise those files on its own.

Frontend (`frontend/tests/`): `format.test.ts`,
`medication-record-form.test.tsx`, `invoice-create-form.test.tsx`,
`counselling-session-form.test.tsx` - pinning the money conversion
(`parseMinorUnits` never goes through a float), "a partial entry stays partial",
"no total crosses the wire", and the follow-up rule.
