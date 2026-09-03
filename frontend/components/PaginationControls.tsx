import Link from "next/link";

interface PaginationControlsProps {
  total: number;
  limit: number;
  offset: number;
  basePath: string;
  extraParams?: Record<string, string | undefined>;
}

/**
 * Plain server-renderable prev/next links (no client JS needed) that
 * preserve whatever filter query params the current page was loaded
 * with. Every Phase 2 list endpoint uses limit/offset pagination (Phase 2
 * spec Section 7), so this single component covers Patients, Encounters,
 * Appointments, and the Audit trail.
 */
export function PaginationControls({
  total,
  limit,
  offset,
  basePath,
  extraParams,
}: PaginationControlsProps) {
  if (total <= limit) return null;

  function buildHref(newOffset: number): string {
    const params = new URLSearchParams();
    if (extraParams) {
      for (const [key, value] of Object.entries(extraParams)) {
        if (value) params.set(key, value);
      }
    }
    params.set("offset", String(newOffset));
    return `${basePath}?${params.toString()}`;
  }

  const hasPrev = offset > 0;
  const hasNext = offset + limit < total;
  const currentPage = Math.floor(offset / limit) + 1;
  const totalPages = Math.max(1, Math.ceil(total / limit));

  return (
    <div className="pagination">
      {hasPrev ? (
        <Link href={buildHref(Math.max(0, offset - limit))}>&larr; Previous</Link>
      ) : (
        <span>&larr; Previous</span>
      )}
      <span>
        Page {currentPage} of {totalPages} ({total} total)
      </span>
      {hasNext ? (
        <Link href={buildHref(offset + limit)}>Next &rarr;</Link>
      ) : (
        <span>Next &rarr;</span>
      )}
    </div>
  );
}
