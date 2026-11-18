import Link from "next/link";
import { notFound, redirect } from "next/navigation";

import { ErrorBanner } from "@/components/ErrorBanner";
import { PaginationControls } from "@/components/PaginationControls";
import { PatientSectionNav } from "@/components/PatientSectionNav";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { apiGet } from "@/lib/api";
import { formatDate, formatMoney } from "@/lib/format";
import { getCurrentUser } from "@/lib/session";
import type { Invoice, Page as ApiPage, Patient } from "@/lib/types";

const PAGE_SIZE = 20;

export default async function PatientBillingPage({
  params,
  searchParams,
}: {
  params: Promise<{ patientId: string }>;
  searchParams: Promise<{ offset?: string; invoice_status?: string }>;
}) {
  const user = await getCurrentUser();
  if (!user) redirect("/login");

  const { patientId } = await params;
  const { offset: offsetParam, invoice_status: statusParam } = await searchParams;
  const offset = Number(offsetParam ?? 0) || 0;

  const patientResult = await apiGet<Patient>(`/api/v1/patients/${patientId}`);
  if (patientResult.status === 404) notFound();
  if (!patientResult.ok || !patientResult.data) {
    return (
      <main className="page">
        <ErrorBanner message={patientResult.error?.message ?? "Failed to load patient."} />
      </main>
    );
  }

  const patient = patientResult.data;
  const result = await apiGet<ApiPage<Invoice>>("/api/v1/invoices", {
    patient_id: patient.id,
    invoice_status: statusParam,
    limit: PAGE_SIZE,
    offset,
  });

  return (
    <main className="page-wide">
      <Link href={`/dashboard/patients/${patient.id}`} className="back-link">
        &larr; {patient.last_name}, {patient.first_name}
      </Link>

      <div className="page-header">
        <div>
          <h1>Billing</h1>
          <p className="muted">
            Invoices raised against this patient&apos;s account. Only an admin can raise, issue or
            void an invoice or record a payment.
          </p>
        </div>
        {user.role === "admin" && (
          <Link href={`/dashboard/patients/${patient.id}/billing/new`} className="button">
            New invoice
          </Link>
        )}
      </div>

      <PatientSectionNav patientId={patient.id} current="billing" />

      <ErrorBanner message={result.error?.message ?? null} />

      {result.data && result.data.items.length === 0 && (
        <p className="empty-state">No invoices raised.</p>
      )}

      {result.data && result.data.items.length > 0 && (
        <table className="data-table">
          <thead>
            <tr>
              <th>Invoice</th>
              <th>Issued</th>
              <th>Total</th>
              <th>Paid</th>
              <th>Balance</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {result.data.items.map((invoice) => (
              <tr key={invoice.id}>
                <td>
                  <Link href={`/dashboard/patients/${patient.id}/billing/${invoice.id}`}>
                    {invoice.invoice_number}
                  </Link>
                </td>
                <td>{formatDate(invoice.issue_date)}</td>
                <td>{formatMoney(invoice.total_minor, invoice.currency)}</td>
                <td>{formatMoney(invoice.amount_paid_minor, invoice.currency)}</td>
                <td>{formatMoney(invoice.balance_due_minor, invoice.currency)}</td>
                <td>
                  <StatusBadge status={invoice.status} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {result.data && (
        <PaginationControls
          total={result.data.total}
          limit={result.data.limit}
          offset={result.data.offset}
          basePath={`/dashboard/patients/${patient.id}/billing`}
          extraParams={{ invoice_status: statusParam }}
        />
      )}
    </main>
  );
}
