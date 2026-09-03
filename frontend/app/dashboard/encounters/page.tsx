import Link from "next/link";
import { redirect } from "next/navigation";

import { ErrorBanner } from "@/components/ErrorBanner";
import { PaginationControls } from "@/components/PaginationControls";
import { StatusBadge } from "@/components/StatusBadge";
import { apiGet } from "@/lib/api";
import { getCurrentUser } from "@/lib/session";
import type { Encounter, Page as ApiPage } from "@/lib/types";

const PAGE_SIZE = 20;

export default async function EncountersPage({
  searchParams,
}: {
  searchParams: Promise<{ offset?: string }>;
}) {
  const user = await getCurrentUser();
  if (!user) redirect("/login");

  const { offset: offsetParam } = await searchParams;
  const offset = Number(offsetParam ?? 0) || 0;

  const result = await apiGet<ApiPage<Encounter>>("/api/v1/encounters", {
    limit: PAGE_SIZE,
    offset,
  });

  return (
    <main className="page-wide">
      <div className="page-header">
        <div>
          <h1>Encounters</h1>
          <p className="muted">
            {user.role === "doctor" ? "Your assigned encounters" : "All encounters"} &middot;{" "}
            {result.data?.total ?? 0} total
          </p>
        </div>
        {user.role === "admin" && (
          <Link href="/dashboard/encounters/new" className="button">
            New encounter
          </Link>
        )}
      </div>

      <ErrorBanner message={result.error?.message ?? null} />

      {result.data && result.data.items.length === 0 && (
        <p className="empty-state">No encounters found.</p>
      )}

      {result.data && result.data.items.length > 0 && (
        <table className="data-table">
          <thead>
            <tr>
              <th>Reason</th>
              <th>Status</th>
              <th>Created</th>
            </tr>
          </thead>
          <tbody>
            {result.data.items.map((encounter) => (
              <tr key={encounter.id}>
                <td>
                  <Link href={`/dashboard/encounters/${encounter.id}`}>{encounter.reason}</Link>
                </td>
                <td>
                  <StatusBadge status={encounter.status} />
                </td>
                <td>{new Date(encounter.created_at).toLocaleString()}</td>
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
          basePath="/dashboard/encounters"
        />
      )}
    </main>
  );
}
