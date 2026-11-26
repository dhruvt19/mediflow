import Link from "next/link";

import { DEFAULT_PAGE_SIZE } from "@/lib/list-params";

/**
 * Segmented status filter above a data table. Each tab is a plain link
 * (works without JavaScript) that keeps the chosen page size and returns to
 * page one.
 */
export function StatusTabs({
  basePath,
  tabs,
  active,
  limit,
  param = "status_filter",
  emptyValueParam = false,
}: {
  basePath: string;
  tabs: readonly { value: string; label: string }[];
  active: string;
  limit: number;
  param?: string;
  /**
   * Send `param=` for the "" tab instead of omitting it — for lists whose
   * server default (no param) is a specific status, not "all".
   */
  emptyValueParam?: boolean;
}) {
  function hrefFor(value: string): string {
    const params = new URLSearchParams();
    if (value || emptyValueParam) params.set(param, value);
    if (limit !== DEFAULT_PAGE_SIZE) params.set("limit", String(limit));
    const qs = params.toString();
    return qs ? `${basePath}?${qs}` : basePath;
  }

  return (
    <nav className="tabs mt-0" aria-label="Filter by status">
      {tabs.map((tab) => (
        <Link
          key={tab.value || "all"}
          href={hrefFor(tab.value)}
          aria-current={active === tab.value ? "page" : undefined}
        >
          {tab.label}
        </Link>
      ))}
    </nav>
  );
}
