/**
 * URL ↔ list paging for the data tables ("Show N entries" + page numbers).
 *
 * Paging lives in the URL (`?limit=&offset=`) so a table view is
 * shareable, survives refresh, and is fetched server-side with the same
 * limit/offset contract the API exposes. Pure and framework-free so the
 * server pages and the client grid agree on one parser.
 */

/** "Show N entries" choices. 100 is the API's MAX_LIMIT. */
export const PAGE_SIZE_OPTIONS = [10, 25, 50, 100] as const;

export type PageSize = (typeof PAGE_SIZE_OPTIONS)[number];

export const DEFAULT_PAGE_SIZE: PageSize = 10;

export interface ListParams {
  limit: PageSize;
  offset: number;
}

function isPageSize(value: number): value is PageSize {
  return (PAGE_SIZE_OPTIONS as readonly number[]).includes(value);
}

/**
 * Parse untrusted query values. Unknown page sizes fall back to the
 * default, and the offset is snapped to a page boundary so "page N" is
 * always well defined.
 */
export function parseListParams(raw: { limit?: string; offset?: string }): ListParams {
  const requested = Number.parseInt(raw.limit ?? "", 10);
  const limit = isPageSize(requested) ? requested : DEFAULT_PAGE_SIZE;
  const rawOffset = Number.parseInt(raw.offset ?? "", 10);
  const offset = Number.isFinite(rawOffset) && rawOffset > 0 ? rawOffset : 0;
  return { limit, offset: Math.floor(offset / limit) * limit };
}

/** "Showing 11 to 20 of 57 entries" — the bottom-of-table summary. */
export function describeRange(offset: number, shown: number, total: number): string {
  if (total === 0 || shown === 0) return `Showing 0 to 0 of ${total} entries`;
  const first = offset + 1;
  const last = offset + shown;
  return `Showing ${first} to ${last} of ${total} ${total === 1 ? "entry" : "entries"}`;
}

/** Number of pages for the pager; at least one so the pager never collapses. */
export function pageCount(total: number, limit: number): number {
  return Math.max(1, Math.ceil(total / limit));
}
