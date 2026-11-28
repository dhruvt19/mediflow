"use client";

import type { GridColDef } from "@mui/x-data-grid";
import Tooltip from "@mui/material/Tooltip";
import type { ReactNode } from "react";

import { PaginatedDataGrid } from "@/components/data-grid/PaginatedDataGrid";
import { StatusBadge } from "@/components/ui/StatusBadge";

export interface AuditRow {
  id: string;
  createdAt: string;
  createdLabel: string;
  /** Full actor id (tooltip) — null for system events. */
  actorId: string | null;
  /** The actor's display name, when the directory could resolve it. */
  actorName: string | null;
  action: string;
  entityType: string;
  entityId: string;
  outcome: string;
}

const COLUMNS: GridColDef<AuditRow>[] = [
  {
    field: "createdAt",
    headerName: "When",
    flex: 0.9,
    minWidth: 180,
    renderCell: ({ row }) => <span className="cell-muted">{row.createdLabel}</span>,
  },
  {
    field: "actorId",
    headerName: "Actor",
    flex: 0.7,
    minWidth: 130,
    renderCell: ({ row }) =>
      row.actorId ? (
        <Tooltip title={row.actorId}>
          {row.actorName ? (
            <span>{row.actorName}</span>
          ) : (
            <span className="mono">{row.actorId.slice(0, 8)}</span>
          )}
        </Tooltip>
      ) : (
        <span className="cell-muted">system</span>
      ),
  },
  {
    field: "action",
    headerName: "Action",
    flex: 1.3,
    minWidth: 220,
    renderCell: ({ value }) => <span className="mono">{value as string}</span>,
  },
  {
    field: "entityType",
    headerName: "Entity",
    flex: 1.2,
    minWidth: 210,
    renderCell: ({ row }) => (
      <Tooltip title={row.entityId}>
        <span className="mono">
          {row.entityType} · {row.entityId.slice(0, 8)}
        </span>
      </Tooltip>
    ),
  },
  {
    field: "outcome",
    headerName: "Outcome",
    flex: 0.6,
    minWidth: 120,
    renderCell: ({ row }) => <StatusBadge status={row.outcome} />,
  },
];

export function AuditTable({
  rows,
  total,
  limit,
  offset,
  toolbar,
}: {
  rows: AuditRow[];
  total: number;
  limit: number;
  offset: number;
  toolbar?: ReactNode;
}) {
  return (
    <PaginatedDataGrid
      label="Audit events"
      rows={rows}
      columns={COLUMNS}
      total={total}
      limit={limit}
      offset={offset}
      toolbar={toolbar}
      emptyTitle="No audit events"
      emptyBody="Recorded system activity will appear here."
    />
  );
}
