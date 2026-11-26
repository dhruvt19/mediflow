/**
 * Audit-log export links (AUD-007).
 *
 * The admin audit page links to the same-origin BFF route
 * `/api/audit-events/export`, which streams the backend's
 * `GET /api/v1/audit-events/export` through `proxyBinaryGet`. Only the list
 * endpoint's own filters and a closed `format` are forwarded; the backend
 * still enforces the admin role, validates every value and caps the rows.
 */

export const AUDIT_EXPORT_FILTERS = [
  "entity_type",
  "entity_id",
  "actor_id",
  "occurred_from",
  "occurred_to",
] as const;

export type AuditExportFilter = (typeof AUDIT_EXPORT_FILTERS)[number];
export type AuditExportFormat = "csv" | "json";

/** Mirrors the backend's `AUDIT_EXPORT_ROW_CAP` (newest events first). */
export const AUDIT_EXPORT_ROW_CAP = 10_000;

const MAX_FILTER_LENGTH = 100;

type FilterSource = URLSearchParams | Partial<Record<AuditExportFilter | "format", string | null | undefined>>;

function read(source: FilterSource, name: AuditExportFilter | "format"): string | undefined {
  const value = source instanceof URLSearchParams ? source.get(name) : source[name];
  return value?.trim() || undefined;
}

/** The forwarded query: known filters only, bounded, `format` defaulting to CSV. */
export function auditExportQuery(source: FilterSource): URLSearchParams {
  const query = new URLSearchParams({ format: read(source, "format") === "json" ? "json" : "csv" });
  for (const name of AUDIT_EXPORT_FILTERS) {
    const value = read(source, name);
    if (value && value.length <= MAX_FILTER_LENGTH) query.set(name, value);
  }
  return query;
}

/** Link for the page's Export button (same-origin BFF route). */
export function auditExportHref(source: FilterSource): string {
  return `/api/audit-events/export?${auditExportQuery(source).toString()}`;
}

/** Backend path the BFF route proxies to. */
export function auditExportBackendPath(source: FilterSource): string {
  return `/api/v1/audit-events/export?${auditExportQuery(source).toString()}`;
}
