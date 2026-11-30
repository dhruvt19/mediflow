import Link from "next/link";
import { notFound, redirect } from "next/navigation";

import { ErrorBanner } from "@/components/ErrorBanner";
import { InvoiceStatusActions } from "@/components/InvoiceStatusActions";
import { PatientSectionNav } from "@/components/PatientSectionNav";
import { RecordPaymentForm } from "@/components/RecordPaymentForm";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { apiGet } from "@/lib/api";
import { formatDateTime, formatDate, formatMoney } from "@/lib/format";
import { belongsToPatient } from "@/lib/record-ownership";
import { getCurrentUser } from "@/lib/session";
import type {
  Invoice,
  InvoiceLine,
  Page as ApiPage,
  Patient,
  Payment,
} from "@/lib/types";

export default async function InvoiceDetailPage({
  params,
}: {
  params: Promise<{ patientId: string; invoiceId: string }>;
}) {
  const user = await getCurrentUser();
  if (!user) redirect("/login");

  const { patientId, invoiceId } = await params;
  const [patientResult, invoiceResult] = await Promise.all([
    apiGet<Patient>(`/api/v1/patients/${patientId}`),
    apiGet<Invoice>(`/api/v1/invoices/${invoiceId}`),
  ]);

  if (patientResult.status === 404 || invoiceResult.status === 404) notFound();
  if (!patientResult.ok || !patientResult.data || !invoiceResult.ok || !invoiceResult.data) {
    return (
      <main className="page">
        <ErrorBanner
          message={
            patientResult.error?.message ?? invoiceResult.error?.message ?? "Failed to load invoice."
          }
        />
      </main>
    );
  }

  const patient = patientResult.data;
  const invoice = invoiceResult.data;
  if (!belongsToPatient(invoice, patient)) notFound();

  const [firstLinesResult, paymentsResult] = await Promise.all([
    apiGet<ApiPage<InvoiceLine>>(`/api/v1/invoices/${invoice.id}/lines`, { limit: 100 }),
    apiGet<ApiPage<Payment>>(`/api/v1/invoices/${invoice.id}/payments`, { limit: 100 }),
  ]);
  let linesResult = firstLinesResult;
  if (firstLinesResult.ok && firstLinesResult.data && firstLinesResult.data.total > 100) {
    const remainingLinesResult = await apiGet<ApiPage<InvoiceLine>>(
      `/api/v1/invoices/${invoice.id}/lines`,
      { limit: 100, offset: 100 },
    );
    linesResult = remainingLinesResult.ok && remainingLinesResult.data
      ? {
          ...firstLinesResult,
          data: {
            ...firstLinesResult.data,
            items: [...firstLinesResult.data.items, ...remainingLinesResult.data.items],
          },
        }
      : remainingLinesResult;
  }

  const isPayable = invoice.status === "issued" || invoice.status === "partially_paid";

  return (
    <main className="page-wide">
      <Link href={`/dashboard/patients/${patient.id}/billing`} className="back-link">
        &larr; Billing
      </Link>

      <div className="page-header">
        <div>
          <h1>{invoice.invoice_number}</h1>
          <p className="muted">
            {invoice.issue_date ? `Issued ${formatDate(invoice.issue_date)}` : "Not yet issued"}
            {invoice.due_date ? ` · Due ${formatDate(invoice.due_date)}` : ""} &middot;{" "}
            <StatusBadge status={invoice.status} />
          </p>
        </div>
        {user.role === "admin" && <InvoiceStatusActions invoice={invoice} />}
      </div>

      <PatientSectionNav patientId={patient.id} current="billing" />

      <section className="card">
        <h2>Summary</h2>
        <dl>
          <dt>Subtotal</dt>
          <dd>{formatMoney(invoice.subtotal_minor, invoice.currency)}</dd>
          <dt>Tax</dt>
          <dd>{formatMoney(invoice.tax_minor, invoice.currency)}</dd>
          <dt>Total</dt>
          <dd>{formatMoney(invoice.total_minor, invoice.currency)}</dd>
          <dt>Paid</dt>
          <dd>{formatMoney(invoice.amount_paid_minor, invoice.currency)}</dd>
          <dt>Balance due</dt>
          <dd>{formatMoney(invoice.balance_due_minor, invoice.currency)}</dd>
          {invoice.notes && (
            <>
              <dt>Notes</dt>
              <dd>{invoice.notes}</dd>
            </>
          )}
        </dl>
      </section>

      <section>
        <div className="section-title">
          <h2>Charges</h2>
        </div>
        <ErrorBanner message={linesResult.error?.message ?? null} />
        {linesResult.data && linesResult.data.items.length === 0 && (
          <p className="empty-state">No charges on this invoice.</p>
        )}
        {linesResult.data && linesResult.data.items.length > 0 && (
          <table className="data-table">
            <thead>
              <tr>
                <th>Description</th>
                <th>Quantity</th>
                <th>Unit price</th>
                <th>Line total</th>
              </tr>
            </thead>
            <tbody>
              {linesResult.data.items.map((line) => (
                <tr key={line.id}>
                  <td>{line.description}</td>
                  <td>{line.quantity}</td>
                  <td>{formatMoney(line.unit_price_minor, invoice.currency)}</td>
                  <td>{formatMoney(line.line_total_minor, invoice.currency)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <section>
        <div className="section-title">
          <h2>Payments</h2>
        </div>
        <ErrorBanner message={paymentsResult.error?.message ?? null} />
        {paymentsResult.data && paymentsResult.data.items.length === 0 && (
          <p className="empty-state">No payments recorded.</p>
        )}
        {paymentsResult.data && paymentsResult.data.items.length > 0 && (
          <table className="data-table">
            <thead>
              <tr>
                <th>Amount</th>
                <th>Method</th>
                <th>Reference</th>
                <th>Paid</th>
              </tr>
            </thead>
            <tbody>
              {paymentsResult.data.items.map((payment) => (
                <tr key={payment.id}>
                  <td>{formatMoney(payment.amount_minor, invoice.currency)}</td>
                  <td>{payment.method.replace(/_/g, " ")}</td>
                  <td>{payment.reference ?? "—"}</td>
                  <td>{formatDateTime(payment.paid_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      {user.role === "admin" && isPayable && (
        <section>
          <div className="section-title">
            <h2>Record a payment</h2>
          </div>
          <p className="muted">
            The outstanding balance is re-checked by the server when you post, so a payment can
            never exceed what is still owed.
          </p>
          <RecordPaymentForm invoice={invoice} />
        </section>
      )}
    </main>
  );
}
