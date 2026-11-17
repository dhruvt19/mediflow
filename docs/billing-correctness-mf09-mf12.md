# Billing correctness: MF-09 through MF-12

Implemented 2 November 2026. Scope: currency scale, decimal parsing, supported
currency validation, and exact JSON amount limits. No storage migration.

## Result and contracts

- MF-09: formatting and invoice/payment parsing use the currency exponent.
  USD, EUR, GBP, INR use two decimal places; JPY uses zero; KWD uses three.
  Integer and fractional display parts are formatted independently, including
  at the maximum exact total. Money is never divided through floating point.
- MF-10: unsigned plain decimal text only. Surrounding whitespace is allowed.
  Grouping separators, signs, scientific notation, nonnumeric text, repeated
  decimal points, and excess precision are rejected. Nothing is stripped,
  truncated or rounded. USD `12.` is accepted; JPY requires whole-number text.
  Blank optional tax means zero; prices require input and payments must be
  positive. The forms preserve the entered text and show validation errors
  before sending requests. Quantities are not silently clamped.
- MF-11: the six codes above form an explicit product allowlist, not support
  for every ISO currency. The API normalizes ASCII case and surrounding
  whitespace. Unknown codes, noncurrency codes and Unicode lookalikes fail
  validation. Frontend policy and backend policy have a parity regression.
- MF-12: new invoice totals, including every quantity-times-price line and tax,
  must be at most 9,007,199,254,740,991 minor units. All components are
  nonnegative, so each subtotal/line is also within that limit. The existing
  per-price, tax and payment limit remains 1,000,000,000,000 minor units.
  Quantity remains 1–100,000, with at most 200 lines. Python integers and
  frontend BigInt compute the bounds exactly. Money and quantity API fields
  now require actual JSON integers; strings, booleans and float values are
  rejected. Wire amounts remain JSON integer minor units.

The existing service/repository responsibilities, server-derived totals,
payment row lock, audit trail, authorization and idempotency behavior remain.
Small stateless money operations remain functions; no artificial inheritance
or wrapper layer was introduced.

Currency reference: [SIX, ISO 4217 maintenance agency](https://www.six-group.com/en/products-services/financial-information/market-reference-data/data-standards.html).
This product uses a deliberately limited subset. No FX conversion, payment
processor-specific exponent, tax calculation or cash-rounding policy is implied.

## Changed source and tests

- `backend/app/schemas/billing.py`: strict inputs, currency and total validation.
- `backend/app/schemas/billing_policy.py`: explicit currency and amount policy.
- `backend/tests/test_billing.py`: real PostgreSQL scale/settlement and boundary
  round-trip/rejection tests, alongside existing lifecycle/concurrency tests.
- `backend/tests/test_billing_policy.py`: schema and cross-language contracts.
- `frontend/lib/billing-policy.json`: frontend policy constants.
- `frontend/lib/money.ts`: strict parsing, field limits and exact formatting.
- `frontend/lib/format.ts`: compatibility re-exports; other formatting retained.
- `frontend/components/InvoiceCreateForm.tsx`: raw text, currency selection,
  exact aggregate validation and visible errors.
- `frontend/components/RecordPaymentForm.tsx`: currency-aware payment validation.
- `frontend/tests/format.test.ts` and `frontend/tests/invoice-create-form.test.tsx`:
  malformed input, 0/2/3 decimals, precision limits, UI errors, legacy behavior.
- This document, `docs/implementation-progress.md`, and evidence under
  `audit/2026-11-02/billing/`.

## Verification

From `backend`:

```powershell
.venv/Scripts/python.exe -m pytest --noconftest -p no:cacheprovider tests/test_billing_policy.py -q
.venv/Scripts/python.exe -m phase12_e2e.run --isolated-acceptance --suite regression --match billing --evidence-dir ../audit/2026-11-02/billing/guarded-regression
.venv/Scripts/ruff.exe check app/schemas/billing.py app/schemas/billing_policy.py tests/test_billing.py tests/test_billing_policy.py
.venv/Scripts/ruff.exe format --check app/schemas/billing.py app/schemas/billing_policy.py tests/test_billing.py tests/test_billing_policy.py
```

Pure policy checks: 25 passed. Guarded billing selection: 55 passed, 2,359
deselected, zero failures. The 25 policy tests are included in those 55;
these are not 80 distinct tests. Actual PostgreSQL invoice creation,
issuance, payment, settlement, concurrent overpayment prevention and exact
safe-boundary response values passed. Oversized aggregates and invalid
currencies/amount types returned 422.

The guard admitted only the approved isolated acceptance container on port
5560. All schema definitions and all 24,977 pre-existing row hashes remained
unchanged. Its container was stopped afterward; volume/history retained.
Evidence: `guarded-regression/selection.json`, `regression.xml`, and
`database-invariants.json`. Original damaged and development databases were
not test targets. No setup, reset, migrations or provider calls ran.

From `frontend`:

```powershell
npm.cmd test -- --pool=threads --maxWorkers=2 --reporter=junit --outputFile=../audit/2026-11-02/billing/frontend-tests.xml
npm.cmd run type-check
npm.cmd run lint
npm.cmd run build
```

Frontend: 165 tests passed across eight files. Type-check and lint passed.
Production build passed. Build-generated changes to `next-env.d.ts` were
restored to its original development type imports. UI submission tests use
mocked fetch; they are distinct from the real PostgreSQL API tests. There
was no browser-through-proxy end-to-end run or full backend acceptance rerun
for this billing change. Existing Vite/Starlette deprecation warnings remain.

## Compatibility and limits

No stored currency or amount was modified. Existing valid supported invoices
keep the integer-minor-unit contract. Clients that sent coerced strings,
floats, bogus currencies or excessive totals must now send valid inputs.

Historically, all syntactically valid three-letter codes were admitted. Existing
unsupported codes are still readable and shown as code plus raw minor units
with an unsupported-currency warning. The payment form refuses to guess their
scale. Existing stored JPY/KWD amounts now display with their correct currency
exponent; if an old caller supplied incorrectly scaled data, those records need
an explicit accounting review. This fix cannot infer the caller's old intent.

Legacy amounts outside the safe JSON range are not rewritten. The frontend
shows an out-of-range warning instead of a rounded monetary value. The old
integer read API still cannot convey such values exactly to JavaScript clients;
any affected history needs a separate reviewed migration or versioned decimal-
string API. No retrospective ledger inventory was run on protected databases.
The new limits apply at the application input boundary; direct SQL writes are
not constrained by a new database migration in this task.

This is focused, tested billing remediation, not production certification.
Restart the existing backend process to load the updated schemas when using
the running local app. No commits or deployments were made.

Next recommended task: MF-05 inbound rate limiting and provider spend controls,
with its own bounded design and acceptance tests.
