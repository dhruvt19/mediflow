"use client";

import MenuItem from "@mui/material/MenuItem";
import Pagination from "@mui/material/Pagination";
import Select from "@mui/material/Select";
import TextField from "@mui/material/TextField";
import InputAdornment from "@mui/material/InputAdornment";
import {
  DataGrid,
  type GridColDef,
  type GridRowIdGetter,
  type GridValidRowModel,
} from "@mui/x-data-grid";
import { Inbox, Search } from "lucide-react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { type ReactNode, useEffect, useMemo, useState, useTransition } from "react";

import { describeRange, PAGE_SIZE_OPTIONS, pageCount } from "@/lib/list-params";

const SEARCH_DEBOUNCE_MS = 350;

export interface GridSearchConfig {
  /** Query-string key the server page reads, e.g. "search". */
  param: string;
  value: string;
  placeholder: string;
}

export interface PaginatedDataGridProps<R extends GridValidRowModel> {
  /** Accessible name for the table, e.g. "Patients". */
  label: string;
  rows: readonly R[];
  columns: GridColDef<R>[];
  getRowId?: GridRowIdGetter<R>;
  /** Server paging state, as returned by the API page envelope. */
  total: number;
  limit: number;
  offset: number;
  /** Server-side search box; omitted where the API has no search. */
  search?: GridSearchConfig;
  /** Extra controls for the toolbar row (status filters, exports…). */
  toolbar?: ReactNode;
  emptyTitle: string;
  emptyBody?: string;
}

/**
 * The application's data table: Material UI DataGrid with DataTables-style
 * chrome — "Show N entries" and search above, "Showing X to Y of N entries"
 * and numbered pages below.
 *
 * Paging and search are server-side and live in the URL, so every view is
 * shareable and the API stays the single source of truth. Column sorting
 * is offered only when every matching row is on screen; sorting one page of
 * a larger result would silently misrepresent the order of the whole set.
 *
 * The grid fills its container and scrolls internally, so long lists never
 * push the page itself into scrolling.
 */
export function PaginatedDataGrid<R extends GridValidRowModel>({
  label,
  rows,
  columns,
  getRowId,
  total,
  limit,
  offset,
  search,
  toolbar,
  emptyTitle,
  emptyBody,
}: PaginatedDataGridProps<R>) {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const [isPending, startTransition] = useTransition();
  const [query, setQuery] = useState(search?.value ?? "");

  function navigate(updates: Record<string, string | undefined>) {
    const next = new URLSearchParams(searchParams.toString());
    for (const [key, value] of Object.entries(updates)) {
      if (value === undefined || value === "") next.delete(key);
      else next.set(key, value);
    }
    const qs = next.toString();
    startTransition(() => {
      router.push(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
    });
  }

  // Debounced server search; a new search always restarts at page one.
  const searchParam = search?.param;
  const searchValue = search?.value ?? "";
  useEffect(() => {
    if (!searchParam || query.trim() === searchValue) return undefined;
    const handle = window.setTimeout(() => {
      const next = new URLSearchParams(searchParams.toString());
      const trimmed = query.trim();
      if (trimmed) next.set(searchParam, trimmed);
      else next.delete(searchParam);
      next.delete("offset");
      const qs = next.toString();
      startTransition(() => {
        router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
      });
    }, SEARCH_DEBOUNCE_MS);
    return () => window.clearTimeout(handle);
  }, [query, searchParam, searchValue, searchParams, pathname, router]);

  // Stable overlay component: an inline arrow would remount on every render.
  const EmptyOverlay = useMemo(
    () =>
      function EmptyOverlay() {
        return <GridEmpty title={emptyTitle} body={emptyBody} />;
      },
    [emptyTitle, emptyBody],
  );

  const page = Math.floor(offset / limit) + 1;
  const allRowsOnScreen = rows.length >= total;

  return (
    <div className="grid-card" aria-busy={isPending}>
      <div className="grid-toolbar">
        <div className="grid-entries">
          <span aria-hidden="true">Show</span>
          <Select
            size="small"
            value={limit}
            onChange={(event) =>
              navigate({ limit: String(event.target.value), offset: undefined })
            }
            inputProps={{ "aria-label": "Entries per page" }}
            sx={{ minWidth: 76, height: 34 }}
          >
            {PAGE_SIZE_OPTIONS.map((size) => (
              <MenuItem key={size} value={size}>
                {size}
              </MenuItem>
            ))}
          </Select>
          <span aria-hidden="true">entries</span>
        </div>
        {toolbar && <div className="grid-toolbar-extra">{toolbar}</div>}
        {search && (
          <TextField
            size="small"
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder={search.placeholder}
            className="grid-search"
            slotProps={{
              htmlInput: { "aria-label": search.placeholder },
              input: {
                startAdornment: (
                  <InputAdornment position="start">
                    <Search size={16} aria-hidden="true" />
                  </InputAdornment>
                ),
              },
            }}
          />
        )}
      </div>

      <div className="grid-body">
        <DataGrid
          aria-label={label}
          rows={rows as R[]}
          columns={columns}
          getRowId={getRowId}
          loading={isPending}
          hideFooter
          disableColumnMenu
          disableRowSelectionOnClick
          disableColumnSorting={!allRowsOnScreen}
          rowHeight={56}
          columnHeaderHeight={44}
          slots={{ noRowsOverlay: EmptyOverlay }}
        />
      </div>

      <div className="grid-footer">
        <p className="grid-range" aria-live="polite">
          {describeRange(offset, rows.length, total)}
        </p>
        <Pagination
          count={pageCount(total, limit)}
          page={page}
          onChange={(_event, value) => navigate({ offset: String((value - 1) * limit) })}
          shape="rounded"
          size="small"
          showFirstButton
          showLastButton
          disabled={isPending}
          aria-label={`${label} pages`}
        />
      </div>
    </div>
  );
}

function GridEmpty({ title, body }: { title: string; body?: string }) {
  return (
    <div className="grid-empty">
      <span className="empty-state-icon" aria-hidden="true">
        <Inbox size={20} strokeWidth={1.8} />
      </span>
      <p className="empty-state-title">{title}</p>
      {body && <p className="empty-state-body">{body}</p>}
    </div>
  );
}
