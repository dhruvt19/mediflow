import type { ReactNode } from "react";

import { cx } from "@/lib/cx";

/**
 * The one data table.
 *
 * Server-compatible (no client directive): pages render it directly from
 * fetched data, and it can also be embedded in client components. Columns
 * are explicit so alignment and header treatment stay consistent across
 * every list in the product; rows render through `renderRow`, which returns
 * one cell per column in the same order.
 *
 * The wrapper is a labelled, focusable scroll region so wide tables scroll
 * horizontally on narrow screens instead of breaking the layout.
 */
export interface DataTableColumn {
  key: string;
  header: ReactNode;
  align?: "left" | "right";
}

interface DataTableProps<T> {
  columns: DataTableColumn[];
  rows: readonly T[];
  rowKey: (row: T) => string;
  renderRow: (row: T) => ReactNode[];
  /** Accessible name for the scroll region / table, e.g. "Patients". */
  label: string;
}

export function DataTable<T>({
  columns,
  rows,
  rowKey,
  renderRow,
  label,
}: DataTableProps<T>) {
  return (
    <div className="table-wrap" role="region" aria-label={label} tabIndex={0}>
      <table className="table">
        <thead>
          <tr>
            {columns.map((column) => (
              <th
                key={column.key}
                scope="col"
                className={cx(column.align === "right" && "num")}
              >
                {column.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={rowKey(row)}>
              {renderRow(row).map((cell, index) => (
                <td
                  key={columns[index]?.key ?? index}
                  className={cx(columns[index]?.align === "right" && "num")}
                >
                  {cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
