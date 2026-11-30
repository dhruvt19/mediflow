# R12 — Ruff format and status badge

## Status

PASS for the R12 acceptance checks.

## Part A — Ruff

Before the edit:

```text
.\.venv\Scripts\ruff.exe format --check phase12_e2e\rebuild_synthetic.py
```

Exit 1. One file would have been reformatted.

After `ruff format` on that file only:

```text
.\.venv\Scripts\ruff.exe format --check phase12_e2e\rebuild_synthetic.py
```

Exit 0. `ruff check` on the file and on the backend tree passed (`All checks passed!`).

The diff is formatting: parentheses, argument wrapping, and continuation lines. The commands and strings are unchanged.

## Part B — one status badge

Canonical module: `frontend/components/ui/StatusBadge.tsx`.

The legacy module `frontend/components/StatusBadge.tsx` was deleted after every importer was moved to `@/components/ui/StatusBadge`.

Pages updated in this change:

- `frontend/app/dashboard/audit/page.tsx`
- `frontend/app/dashboard/appointments/page.tsx`
- `frontend/app/dashboard/appointments/[appointmentId]/page.tsx`
- `frontend/app/dashboard/patients/[patientId]/medications/page.tsx`
- `frontend/app/dashboard/patients/[patientId]/medications/[recordId]/page.tsx`
- `frontend/app/dashboard/patients/[patientId]/billing/page.tsx`
- `frontend/app/dashboard/patients/[patientId]/billing/[invoiceId]/page.tsx`
- `frontend/app/dashboard/patients/[patientId]/counselling/page.tsx`
- `frontend/app/dashboard/patients/[patientId]/counselling/[sessionId]/page.tsx`

A search of `frontend` for `components/StatusBadge` (the legacy path) returns no matches. Existing callers that already used `@/components/ui/StatusBadge` were left on that path.

## Frontend typecheck

```text
npm run type-check
```

Exit 2. Both errors are outside the badge change:

- `components/PatientIntakeWorkflow.tsx(316,24)` — `data` is not on the busy state
- `components/workflow/WorkflowActionPanel.tsx(87,20)` — same pattern

Those files were not edited for R12. No badge file appears in the typecheck output.
